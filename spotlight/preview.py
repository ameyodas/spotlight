"""The pane on the right: what's selected, previewed (files, folders, projects, the web answer)."""
import hashlib
import json
import os
import re
import socket
import subprocess
import threading
import urllib.parse
import urllib.request

from gi.repository import GLib, Gdk, GdkPixbuf, Gio, Gtk, Pango

from apps_lib import read_history
from projects_lib import ago
from actions import palette
from config import HAS_ASK, BODY_H, CACHE, DDG, DDG_SUGGEST, PANE_W, SITES, UA, WIDTH, WIKI_FIND, WIKI_SUMMARY
from common import G, R, file_kind, size_text, tilde


class PreviewMixin:

    def preview_later(self, r):
        self.pv_timer = 0
        self.show_preview(r)
        return False

    # ── preview pane
    def clear_pane(self):
        """A fresh preview: its content in an area that gets what the options at the foot leave
        over, cut off at the bottom when it's longer (a long README never pushes them off)."""
        while (c := self.pane.get_first_child()) is not None:
            self.pane.remove(c)
        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        clip = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                  propagate_natural_height=False, vexpand=True, child=self.content)
        clip.add_css_class("pv-clip")
        self.pane.append(clip)

    def pv(self, text, css, **kw):
        kw.setdefault("max_width_chars", 1)               # never widens the pane: it wraps in what it gets
        lab = Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, hexpand=True, **kw)
        lab.add_css_class(css)
        self.content.append(lab)
        return lab

    def pv_glyph(self, glyph):
        g = Gtk.Label(label=glyph, halign=Gtk.Align.START, margin_bottom=4)
        g.add_css_class("pv-glyph")
        self.content.append(g)

    def pv_options(self, r):
        """What you can do with it, at the foot of the preview: the same list as Tab (or a right-click)."""
        row = self.target()
        opts = self.options(r, row) if row is not None else []
        if not opts:
            return
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, valign=Gtk.Align.END)
        box.add_css_class("pv-acts")
        if len(opts) > 7:                                 # the first few and the last two (Remove from Recent, the bin)
            opts = opts[:5] + opts[-2:]
        for glyph, label, cb, *rest in opts:
            hint, danger = (rest + ["", False])[:2]
            b = Gtk.Button(focusable=False)
            b.add_css_class("pv-act")
            if danger:
                b.add_css_class("danger")
            line = Gtk.Box(spacing=9)
            icon = Gtk.Label(label=glyph)
            icon.add_css_class("item-icon")
            line.append(icon)
            lab = Gtk.Label(label=label, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END, max_width_chars=1)
            lab.add_css_class("item-label")
            line.append(lab)
            if hint:
                m = Gtk.Label(label=hint)
                m.add_css_class("item-meta")
                line.append(m)
            b.set_child(line)
            b.set_cursor(Gdk.Cursor.new_from_name("pointer"))
            b.connect("clicked", lambda _b, cb=cb: cb())
            box.append(b)
        self.pane.append(box)

    def show_preview(self, r):
        self.pv_token += 1
        token = self.pv_token
        self.clear_pane()
        self.pane_box.set_visible(r is not None)
        self.left.set_visible(not self.big)
        self.pane_box.set_hexpand(self.big)
        if r is None:
            return
        w = WIDTH - 40 if self.big else PANE_W - 32
        k = r.kind
        if k == "project":
            self.preview_project(r, token)
        elif k == "host":
            self.preview_host(r, token)
        elif k == "forward":
            self.pv_glyph(G["fwd"])
            self.pv(r.title, "pv-title")
            self.pv("A port forward started from here. Enter stops it.", "pv-sub")
        elif k == "do":
            self.pv_glyph(r.glyph)
            self.pv(r.title, "pv-title")
            self.pv(r.meta, "pv-sub")
        elif k == "app":
            a = r.data
            img = Gtk.Image.new_from_gicon(r.gicon)
            img.set_pixel_size(64)
            img.set_halign(Gtk.Align.START)
            self.content.append(img)
            self.pv(a.name, "pv-title")
            desc = a.info.get_description() or a.info.get_generic_name() or ""
            if desc:
                self.pv(desc, "pv-sub", lines=4, ellipsize=Pango.EllipsizeMode.END)
            wins = self.windows_of(a)
            n = read_history().get(a.id, 0)
            self.pv(f"Open · {len(wins)} window{'s' * (len(wins) != 1)}" if wins
                    else f"Opened {n} time{'s' * (n != 1)}" if n else "Not opened yet", "pv-cap")
        elif k in ("file", "folder", "path") and r.data:
            self.preview_path(r.data, w, token)
        elif k == "action":
            a = r.data
            self.pv_glyph(a[1])
            self.pv(a[2], "pv-title")
            if r.state is not None:
                self.pv(f"It's {'on' if r.state else 'off'}. Enter turns it {'off' if r.state else 'on'}.", "pv-sub")
            elif a[3]:
                self.pv(a[3], "pv-sub")
            if a[0] in palette.CONFIRM:
                self.pv("Asks first", "pv-cap")
        elif k == "calc":
            expr, res, err = r.data
            self.pv(expr or "12*7 · 5 ft to cm · 20 usd to inr · 30 °C to °F · x+2=5", "pv-sub")
            if res:
                self.pv(res, "pv-big", selectable=False)
            if err:
                self.pv(err, "pv-err")
            self.pv("qalc: units, currencies, equations, bases", "pv-cap")
        elif k == "shell":
            code = self.pv(f"$ {r.data}▍" if r.data else "$ ▍", "pv-code", selectable=False)
            code.set_wrap_mode(Pango.WrapMode.CHAR)
            self.pv("Runs in a floating terminal, in your shell. It stays open if the command fails.", "pv-sub")
        elif k == "ask":
            self.pv_glyph(G["ask"])
            self.pv("Ask Claude", "pv-title")
            self.pv("Hands your question to the Ask Claude card (Super+A), which answers in the fast model.",
                    "pv-sub")
        elif k == "web":
            self.preview_web(r, token)
        elif k == "site":
            self.pv_glyph(r.glyph)
            name = SITES[r.data[0]][0]
            self.pv(name, "pv-title")
            self.pv(f"Searches {name} for what you type after @{r.data[0]}" if not r.data[1]
                    else f"Opens {name}'s results in the browser", "pv-sub")
        elif k in ("confirm", "cancel"):
            self.pv_glyph(G["power"] if k == "confirm" else G["x"])
            self.pv(palette.CONFIRM.get(self.confirming[0], "") if self.confirming else "", "pv-sub")
        self.pv_options(r)

    def preview_host(self, r, token):
        """What ssh would do (ssh -G: no connection made): where it goes, as whom, with which key, through
        what; whether it answers, whether you're logged in now, how often you've been."""
        h = r.data
        self.pv_glyph(G["host"])
        self.pv(h["label"], "pv-title")
        state = {True: "reachable now", False: "not reachable now", None: "behind a jump host"}
        bits = [state[self.host_on[h["key"]]] if h["key"] in self.host_on else
                "not checked" if not h["when"] else "checking…"]
        if n := len(self.ssh_live.get(h["key"], [])):
            bits.insert(0, "open in a window" if n == 1 else f"open in {n} windows")
        self.pv(" · ".join(bits).capitalize(), "pv-sub")
        grid = Gtk.Grid(column_spacing=12, row_spacing=3, margin_top=4)
        self.content.append(grid)
        if h["when"]:
            n = h.get("count", 0)
            self.pv(f"Connected {n} time{'s' if n != 1 else ''} · last {ago(h['when'])} ago" if n else
                    f"Last connected {ago(h['when'])} ago", "pv-cap")
        self.pv("Saved in ~/.ssh/config" if h["saved"] else "From your history", "pv-cap")

        def work():
            try:
                out = subprocess.run(["ssh", "-G", *(["-p", h["port"]] if h["port"] else []), h["dest"]],
                                     capture_output=True, text=True, timeout=2).stdout
            except (OSError, subprocess.TimeoutExpired):
                out = ""
            cfg = {}
            for ln in out.splitlines():
                k, _, v = ln.partition(" ")
                cfg.setdefault(k, []).append(v)
            host = (cfg.get("hostname") or [h["dest"].split("@")[-1]])[0]
            try:
                ip = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)[0][4][0]
            except (OSError, UnicodeError):
                ip = ""
            GLib.idle_add(done, cfg, host, ip)

        def done(cfg, host, ip):
            if token != self.pv_token:
                return False
            keys = [k for k in cfg.get("identityfile", []) if os.path.isfile(os.path.expanduser(k))]
            jump = [j for j in cfg.get("proxyjump", []) if j != "none"]
            rows = [("Host", host + (f"  ({ip})" if ip and ip != host else "")),
                    ("User", (cfg.get("user") or [""])[0]),
                    ("Port", "" if (cfg.get("port") or ["22"])[0] == "22" else cfg["port"][0]),
                    ("Key" if h["haskey"] else "Tries", ", ".join(tilde(os.path.expanduser(k)) for k in keys[:2])),
                    ("Through", ", ".join(jump)),
                    ("Forwards", "\n".join(f.replace(" ", " → ", 1) for f in cfg.get("localforward", [])))]
            for n, (key, val) in enumerate((k, v) for k, v in rows if v):
                a = Gtk.Label(label=key, xalign=0, yalign=0)
                a.add_css_class("pv-cap")
                b = Gtk.Label(label=val, xalign=0, hexpand=True, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                              max_width_chars=1)
                b.add_css_class("pv-sub")
                grid.attach(a, 0, n, 1, 1)
                grid.attach(b, 1, n, 1, 1)
            return False
        threading.Thread(target=work, daemon=True).start()

    def preview_project(self, r, token):
        p = r.data
        self.pv_glyph(G.get(p.icon, G["repo"]))
        self.pv(p.name, "pv-title")
        if p.stack:
            self.pv(" · ".join(p.stack), "pv-sub")
        sync = ("local only" if p.ahead is None and p.branch != "detached" else
                " · ".join(x for x in (f"{p.ahead} to push" if p.ahead else "", f"{p.behind} to pull" if p.behind else "")
                           if x) or "up to date")
        self.pv(" · ".join((f"on {p.branch}", f"{p.changed} changed" if p.changed else "clean", sync)), "pv-sub")
        self.pv(tilde(p.shown_path), "pv-cap", ellipsize=Pango.EllipsizeMode.START)
        holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.content.append(holder)

        def work():
            def git(*a):
                try:
                    return subprocess.run(["git", "-C", p.path, *a], capture_output=True, text=True, timeout=2,
                                          env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"}).stdout.rstrip()
                except (OSError, subprocess.TimeoutExpired):
                    return ""
            last = git("log", "-1", "--format=%s%n%cr")
            url = git("remote", "get-url", "origin")         # git@host:owner/repo.git -> host/owner/repo
            remote = re.sub(r"^(\w+://)?([^@/]+@)?", "", url).replace(":", "/", 1).removesuffix(".git") if url else ""
            files = git("status", "--porcelain").splitlines()[:6]
            readme = ""
            for name in ("README.md", "README", "readme.md"):
                try:
                    text = open(os.path.join(p.path, name), errors="replace").read(1500).splitlines()
                    readme = "\n".join([re.sub(r"\*\*|__|`", "", ln.lstrip("# ")) for ln in text   # plain text
                                        if ln.strip() and not ln.startswith(("[!", "<", "!["))][:4])
                    break
                except OSError:
                    pass
            GLib.idle_add(done, last, remote, files, readme)

        def done(last, remote, files, readme):
            if token != self.pv_token:
                return False
            def lab(text, css):
                x = Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, hexpand=True,
                              max_width_chars=1)
                x.add_css_class(css)
                holder.append(x)
            if remote:
                lab(remote, "pv-cap")
            if last:
                msg, _, when = last.partition("\n")
                lab(f"Last commit {when}: {msg}", "pv-sub")
            if files:
                lab("\n".join(f[3:] for f in files), "pv-code")
            elif readme:
                lab(readme, "pv-sub")
            return False
        threading.Thread(target=work, daemon=True).start()

    def preview_path(self, path, w, token):
        try:
            st = os.stat(path)
        except OSError:
            return
        kind = file_kind(path)
        h = min(int(w * 0.75), BODY_H - 130)
        holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.content.append(holder)
        if kind == "folder":
            self.pv_glyph(G["folder"])
            try:
                names = sorted((e.name + "/" if e.is_dir() else e.name) for e in os.scandir(path)
                               if not e.name.startswith("."))
            except OSError:
                names = []
            dirs = sum(n.endswith("/") for n in names)
            listing = "\n".join(names[:14 if self.big else 9]) + ("\n…" if len(names) > (14 if self.big else 9) else "")
            if names:
                self.pv(listing, "pv-code", selectable=False)
            self.pv(os.path.basename(path) or path, "pv-title")
            self.pv(f"{dirs} folders · {len(names) - dirs} files", "pv-sub")
        else:
            if kind in ("photo", "movie", "pdf"):
                self.thumbnail(path, st, kind, w, h, holder, token)
            elif kind in ("code", "text") or st.st_size < 200_000 and self.is_text(path):
                try:
                    with open(path, errors="replace") as f:
                        text = f.read(4000)
                    lines = text.splitlines()[:30 if self.big else 14]
                    self.pv("\n".join(ln[:90] for ln in lines) or "(empty)", "pv-code", selectable=False)
                except OSError:
                    pass
            else:
                self.pv_glyph(G[kind])
            self.pv(os.path.basename(path), "pv-title")
            self.pv(f"{size_text(st.st_size)} · edited {ago(st.st_mtime)} ago", "pv-sub")
        self.pv(tilde(os.path.dirname(path)), "pv-cap", ellipsize=Pango.EllipsizeMode.START)

    @staticmethod
    def is_text(path):
        ctype, _ = Gio.content_type_guess(path, None)
        return Gio.content_type_is_a(ctype, "text/plain")

    def thumbnail(self, path, st, kind, w, h, holder, token):
        """An image scaled down, a video's frame or a PDF's first page: made off the main thread,
        cached in ~/.cache/spotlight/thumbs."""
        def work():
            src = path
            if kind != "photo" or path.lower().endswith((".heic", ".avif")):
                os.makedirs(f"{CACHE}/thumbs", exist_ok=True)
                key = hashlib.sha1(f"{path}:{st.st_mtime}".encode()).hexdigest()
                src = f"{CACHE}/thumbs/{key}.png"
                if not os.path.exists(src):
                    if kind == "movie":
                        cmd = ["ffmpeg", "-v", "quiet", "-ss", "3", "-i", path, "-frames:v", "1",
                               "-vf", "scale=640:-1", "-y", src]
                    elif kind == "pdf":
                        cmd = ["pdftoppm", "-png", "-singlefile", "-f", "1", "-l", "1", "-scale-to", "640",
                               path, src[:-4]]
                    else:
                        cmd = ["magick", path + "[0]", "-resize", "640x640", src]
                    try:
                        subprocess.run(cmd, timeout=6, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(src, w, h, True)
                ok, png = pb.save_to_bufferv("png", [], [])           # a texture, the non-deprecated way
                GLib.idle_add(done, (pb.get_width(), pb.get_height(), GLib.Bytes.new(png)) if ok else None)
            except GLib.Error:
                GLib.idle_add(done, None)

        def done(pb):
            if token != self.pv_token:
                return False
            if pb is None:
                g = Gtk.Label(label=G[kind], halign=Gtk.Align.START)
                g.add_css_class("pv-glyph")
                holder.append(g)
                return False
            pw, ph, png = pb
            pic = Gtk.Picture.new_for_paintable(Gdk.Texture.new_from_bytes(png))
            pic.set_size_request(pw, ph)
            pic.set_halign(Gtk.Align.START)
            pic.set_can_shrink(True)
            pic.add_css_class("thumb")
            pic.set_overflow(Gtk.Overflow.HIDDEN)
            holder.append(pic)
            return False
        holder.set_size_request(-1, 40)
        threading.Thread(target=work, daemon=True).start()

    def preview_web(self, r, token):
        q = r.data
        ans = self.ddg.get(q)
        if q not in self.ddg:
            self.ddg[q] = None
            threading.Thread(target=self.fetch_web, args=(q, r.meta != "suggestion"), daemon=True).start()
        if ans is None:
            self.pv("Looking it up…", "pv-sub")
            return
        if ans.get("img"):
            pw, ph, png = ans["img"]
            pic = Gtk.Picture.new_for_paintable(Gdk.Texture.new_from_bytes(png))
            pic.set_size_request(pw, ph)
            pic.set_halign(Gtk.Align.START)
            pic.set_can_shrink(True)
            pic.add_css_class("thumb")
            pic.set_overflow(Gtk.Overflow.HIDDEN)
            self.content.append(pic)
        if not ans.get("text"):
            self.pv(q, "pv-title")
            self.pv("No quick answer for this. " + ("Shift+Enter asks Claude instead; " if HAS_ASK else "")
                    + "Enter shows the search results.", "pv-sub")
        else:
            self.pv(ans["heading"] or q, "pv-title")
            lines = 24 if self.big else 6 if ans.get("img") else 11   # room left for the options below
            self.pv(ans["text"], "pv-sub", lines=lines, ellipsize=Pango.EllipsizeMode.END)
            if ans["source"]:
                self.pv(f"From {ans['source']}", "pv-cap")

    @staticmethod
    def get_json(url):
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=4) as resp:
            return json.loads(resp.read(2_000_000).decode("utf-8", "replace"))

    def fetch_web(self, q, suggest):
        """DuckDuckGo's instant answer, else Wikipedia's summary; its picture; and (for the
        typed search, not a suggestion) DuckDuckGo's suggestions."""
        ans = {"heading": "", "text": "", "source": "", "url": "", "image": "", "img": None, "suggestions": []}
        try:
            d = self.get_json(DDG + urllib.parse.quote(q))
            text = d.get("AbstractText") or d.get("Answer") or d.get("Definition") or ""
            image = d.get("Image") or ""
            ans.update(heading=d.get("Heading", ""), text=str(text),
                       source=d.get("AbstractSource") or d.get("DefinitionSource") or "",
                       url=d.get("AbstractURL") or d.get("DefinitionURL") or "",
                       image="https://duckduckgo.com" + image if image.startswith("/") else image)
        except (OSError, ValueError):
            pass
        if not ans["text"]:
            try:
                found = self.get_json(WIKI_FIND + urllib.parse.quote(q))
                if found[1]:
                    w = self.get_json(WIKI_SUMMARY + urllib.parse.quote(found[1][0].replace(" ", "_")))
                    if w.get("type") != "disambiguation" and w.get("extract"):
                        ans.update(heading=w.get("title", ""), text=w["extract"], source="Wikipedia",
                                   url=w.get("content_urls", {}).get("desktop", {}).get("page", ""),
                                   image=(w.get("thumbnail") or {}).get("source", ""))
            except (OSError, ValueError, IndexError, TypeError):
                pass
        GLib.idle_add(self.got_web, q, dict(ans))        # the text now; the picture and suggestions follow
        if ans["image"]:
            try:
                req = urllib.request.Request(ans["image"], headers=UA)
                with urllib.request.urlopen(req, timeout=4) as resp:
                    data = resp.read(3_000_000)
                loader = GdkPixbuf.PixbufLoader()
                loader.write(data)
                loader.close()
                pb = loader.get_pixbuf()
                w, h = PANE_W - 32, 120
                scale = min(w / pb.get_width(), h / pb.get_height(), 1)
                pb = pb.scale_simple(max(1, int(pb.get_width() * scale)), max(1, int(pb.get_height() * scale)),
                                     GdkPixbuf.InterpType.BILINEAR)
                ok, png = pb.save_to_bufferv("png", [], [])
                if ok:
                    ans["img"] = (pb.get_width(), pb.get_height(), GLib.Bytes.new(png))
            except (OSError, GLib.Error, ZeroDivisionError, AttributeError):
                pass
        if suggest:
            try:
                sug = self.get_json(DDG_SUGGEST + urllib.parse.quote(q))
                ans["suggestions"] = [x for x in sug[1] if x.lower() != q.lower()][:4]
            except (OSError, ValueError, IndexError, TypeError):
                pass
        GLib.idle_add(self.got_web, q, ans)

    def got_web(self, q, ans):
        self.ddg[q] = ans
        row = self.list.get_selected_row()
        r = getattr(row, "r", None) if row else None
        if r and r.kind == "web" and r.data == q:
            if ans["suggestions"] and r.meta != "suggestion" and not getattr(row, "suggested", False):
                row.suggested = True
                at = self.results.index(row) + 1
                for i, text in enumerate(ans["suggestions"]):
                    sr = Gtk.ListBoxRow(child=self.row_widget(
                        R("web", text, "suggestion", G["find"])))
                    sr.add_css_class("result")
                    sr.r = R("web", text, "suggestion", G["find"], key="web:" + text, data=text)
                    self.list.insert(sr, row.get_index() + 1 + i)
                    self.results.insert(at + i, sr)
            self.show_preview(r)
        return False
