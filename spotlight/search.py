"""What's typed -> the rows: apps, files, actions, windows, modes, ranked together."""
import json
import math
import os
import re
import socket
import subprocess
import sys
import threading
import time

from gi.repository import GLib, Gio, Gtk

from apps_lib import load_apps, read_history
from theme_css import key_hints
from actions import HAS_ACTIONS, palette
from config import HAS_ASK, CHIPS, EDITOR_NAME, PLACEHOLDER, SITES, STATE
from common import G, R, file_kind, load_json, match, save_json, tilde
from projects_lib import Project


class SearchMixin:

    # ── data
    def reload_apps(self):
        self.apps = load_apps()

    def load_actions(self):
        listed = load_json(palette.LISTED, {})
        self.actions = list(listed.values())             # [id, glyph, title, state, command], ranked

    def refresh_actions(self):
        """The palette's states (night light on?) and binds change: work them out in the background."""
        if not palette.__file__:
            return
        def work():
            subprocess.run([sys.executable, palette.__file__, "--refresh"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            GLib.idle_add(self.got_actions)
        threading.Thread(target=work, daemon=True).start()

    def got_actions(self):
        self.load_actions()
        if self.win.get_visible() and (self.chip == "actions" or not self.entry.get_text().strip()):
            self.search()
        return False

    def read_windows(self):
        try:                                              # straight over Hyprland's socket: no hyprctl process
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(1)
            sock.connect(f"{os.environ.get('XDG_RUNTIME_DIR')}/hypr/"
                         f"{os.environ.get('HYPRLAND_INSTANCE_SIGNATURE')}/.socket.sock")
            sock.sendall(b"j/clients")
            data = b""
            while chunk := sock.recv(65536):
                data += chunk
            sock.close()
            clients = json.loads(data)
        except (OSError, ValueError):
            clients = []
        wins = {}
        for c in clients:
            if c.get("mapped", True) and c.get("class"):
                wins.setdefault(c["class"].lower(), []).append(c)
        for v in wins.values():
            v.sort(key=lambda c: c.get("focusHistoryID", 99))
        self.windows = wins

    def windows_of(self, app):
        keys = {app.id.removesuffix(".desktop").lower()}
        keys.add(app.id.removesuffix(".desktop").split(".")[-1].lower())
        wm = app.info.get_startup_wm_class()
        if wm:
            keys.add(wm.lower())
        exe = app.info.get_executable()
        if exe:
            keys.add(os.path.basename(exe).lower())
        return [c for k in keys for c in self.windows.get(k, [])]

    # ── remembering picks (recent list when empty, and a boost in the ranking)
    def remember(self, r):
        if r.kind not in ("app", "file", "folder", "action", "shell", "web", "site", "project", "host") or (r.kind == "site" and not r.data[1]):
            return
        c = self.state["count"].setdefault(r.key, {"n": 0, "t": 0})
        c["n"] += 1
        c["t"] = time.time()
        data = r.data.id if r.kind == "app" else r.data.path if r.kind == "project" else \
            r.data["key"] if r.kind == "host" else r.data
        entry = {"kind": r.kind, "key": r.key, "data": data}
        self.state["recent"] = [entry] + [e for e in self.state["recent"] if e["key"] != r.key][:29]
        save_json(STATE, self.state)

    def boost(self, key):
        c = self.state["count"].get(key)
        if not c:
            return 0
        return min(24, 8 * math.log2(1 + c["n"]) / (1 + (time.time() - c["t"]) / 1209600))   # halves in two weeks

    # ── results
    def app_row(self, a, score=0.0):
        wins = self.windows_of(a)
        meta = "Switch to" if wins else ""
        return R("app", a.name, meta, gicon=a.info.get_icon() or Gio.ThemedIcon.new("application-x-executable"),
                 key="app:" + a.id, data=a, score=score)

    def file_row(self, path, score=0.0):
        kind = "folder" if os.path.isdir(path) else "file"
        return R(kind, os.path.basename(path) or path, tilde(os.path.dirname(path)), G[file_kind(path)],
                 key="file:" + path, data=path, score=score)

    def action_row(self, a, score=0.0):
        aid, glyph, title, state, cmd = a[:5]
        on = {"on": True, "off": False}.get(state)
        return R("action", title, "" if on is not None else state, glyph, key="action:" + aid, data=a,
                 score=score, state=on, danger=aid in palette.CONFIRM)

    def search(self):
        self.touch()
        self.big = False
        text = self.entry.get_text()
        s = text.strip()
        if self.confirming:
            return self.show_confirm()
        head = s[:1]
        self.pin_sel = None
        if not self.chip:
            chip, rest = self.chip_from(text)
            if chip:
                return self.set_chip(chip, rest)
        self.fill_pins(not s and not self.chip)
        chip = self.chip or ""
        if chip == "calc":
            rows, mode, foot = self.calc_rows(s), "", key_hints(
                "Enter", "copy", "Ctrl+Enter", "copy with the sum", "Backspace", "all", "Esc", "close")
        elif chip in ("actions", "settings", "cat"):
            rows, mode, foot = self.action_rows(s.lower(), None if chip == "actions" else chip), "", key_hints(
                "Enter", "run", "Tab", "more", "Backspace", "all", "Esc", "close")
        elif chip == "shell":
            rows = [R("shell", f"Run  {s}" if s else "Type a command…", "in a terminal" if s else "",
                      G["terminal"], key="shell:" + s, data=s)]
            mode, foot = "", key_hints("Enter", "run", "Ctrl+Enter", "run and keep open", "Backspace", "all",
                                       "Esc", "close")
        elif chip == "ask":
            rows = [R("ask", s or "Ask Claude anything…", "Ask Claude" if s else "", G["ask"], data=s)]
            mode, foot = "", key_hints("Enter", "ask", "Backspace", "all", "Esc", "close")
        elif chip == "files":
            rows, mode, foot = self.path_rows(self.typed_path()), "", key_hints(
                "Tab", "complete", "Enter", "open", "Ctrl+Enter", "terminal here", "Backspace", "all", "Esc", "close")
        elif chip == "web":
            rows = ([R("web", f"Search DuckDuckGo for “{s}”", "", G["web"], key="web:" + s, data=s)] if s
                    else ["Type what to search for"])
            mode, foot = "", key_hints("Enter", "search", "Ctrl+Enter", "first result",
                                       *(("Shift+Enter", "ask Claude") if HAS_ASK else ()), "Esc", "close")
        elif chip.startswith("site:"):
            rows, mode, foot = self.site_rows(f"{chip[5:]} {s}") if s else ["Type what to search for"], "", key_hints(
                "Enter", "search", "Backspace", "all", "Esc", "close")
        elif chip == "forward":
            m = re.fullmatch(r"(\d+)(?::(\d+))?", s.replace(" ", ""))
            label = self.fwd["host"]["label"]
            rows = ([R("fwdgo", f"Forward localhost:{m[1]} → {label}:{m[2] or m[1]}", "Enter starts it", G["fwd"],
                       data=(m[1], m[2] or m[1]))] if m else
                    [f"Which port on {label}? 8080, or local:remote like 3000:8080"])
            mode, foot = "", key_hints("Enter", "next", "Esc", "back")
        elif chip == "password":
            f = self.fwd
            rows = [R("fwdgo", f"Forward localhost:{f['l']} → {f['host']['label']}:{f['r']}",
                      "Enter with this password", G["key"], data=(f["l"], f["r"]))]
            mode, foot = "", key_hints("Enter", "forward", "Esc", "back")
        elif chip == "projects":
            rows, mode, foot = self.project_rows(s.lower()), "", key_hints(
                "Enter", EDITOR_NAME, "Ctrl+Enter", "terminal", "Tab", "more", "Backspace", "all", "Esc", "close")
        elif self.chip == "ssh":
            rows, mode, foot = self.ssh_rows(s.lower()), "", key_hints(
                "Enter", "connect", "Ctrl+Enter", "files", "Tab", "more", "Backspace", "all", "Esc", "close")
        elif not s:
            rows, mode, foot = self.empty(), "", key_hints(
                "=", "calc", *((">", "actions") if HAS_ACTIONS else ()), "!", "shell", "~", "files", "#", "projects",
                "ssh", "hosts", *(("?", "Claude") if HAS_ASK else ()), "@", "web", "Esc", "close")
        elif head == "@":                                   # "@" then a site's name: the list of sites
            rows, mode, foot = self.site_rows(text.lstrip()[1:]), "", key_hints(
                "Tab", "pick a site", "Space", "the web", "Esc", "clear")
        else:
            rows, mode, foot = self.mixed(s.lower(), s), "", key_hints(
                "Enter", "open", "Ctrl+Enter", "alternative", "Tab", "more", "Shift+Space", "bigger", "Esc", "clear")
        self.mode.set_label(mode)
        self.foot.set_label(foot)
        self.fill(rows)

    def empty(self):
        """Nothing typed: what you picked lately, then every app A to Z (the pinned ones sit above)."""
        rows, by_id = [], {a.id: a for a in self.apps}
        acts = {a[0]: a for a in self.actions}
        for e in self.state["recent"]:
            kind, data = e["kind"], e["data"]
            if kind == "project" and os.path.isdir(data):
                rows.append(self.project_row(next((p for p in self.projects if p.path == data), Project(data))))
            elif kind == "host" and (h := next((h for h in self.hosts if h["key"] == data), None)):
                rows.append(self.host_row(h))
            elif kind == "app" and data in by_id:
                rows.append(self.app_row(by_id[data]))
            elif kind in ("file", "folder") and os.path.exists(data):
                rows.append(self.file_row(data))
            elif kind == "action" and data and data[0] in acts:
                rows.append(self.action_row(acts[data[0]]))
            elif kind == "shell":
                rows.append(R("shell", f"Run  {data}", "in a terminal", G["terminal"], key=e["key"], data=data))
            elif kind == "web":
                rows.append(R("web", f"Search DuckDuckGo for “{data}”", "", G["web"], key=e["key"], data=data))
            elif kind == "site" and data and data[0] in SITES:
                name, glyph, _ = SITES[data[0]]
                rows.append(R("site", f"Search {name} for “{data[1]}”", "@" + data[0], chr(glyph), key=e["key"],
                              data=tuple(data)))
            if len(rows) == 6:
                break
        rows = (["Recent"] + rows) if rows else []
        return rows + ["All apps"] + [self.app_row(a) for a in self.apps]

    def mixed(self, q, raw):
        hist = read_history()
        apps = []
        for a in self.apps:
            sc = match(q, a.name)
            if sc < 60:
                gen = a.info.get_generic_name() or ""
                kw = " ".join(a.info.get_keywords() or [])
                exe = os.path.basename(a.info.get_executable() or "")
                # its other names count only when they really match (a stray letter in a keyword doesn't)
                sc = max([sc] + [m * w for m, w in ((match(q, gen), 0.7), (match(q, kw), 0.6), (match(q, exe), 0.7))
                                 if m >= 58])
            if sc:
                apps.append(self.app_row(a, sc + min(14, 4 * math.log2(1 + hist.get(a.id, 0)))
                                         + self.boost("app:" + a.id)))
        acts = []
        for a in self.actions:
            if a[0].startswith("group:"):
                continue
            said = match(q, palette.SAYS.get(a[0], ""))
            sc = max(match(q, a[2]), said * 0.7 if said >= 58 else 0)
            if sc:
                acts.append(self.action_row(a, sc * 0.9 + self.boost("action:" + a[0])))
        files = []
        if len(q) >= 2:
            for path, name in self.files:
                if q not in name:
                    continue
                sc = match(q, name)
                if sc >= 60:
                    files.append((sc - path.count("/") * 0.8 + self.boost("file:" + path), path))
            files.sort(key=lambda f: -f[0])
            files = [self.file_row(p, sc * 0.85) for sc, p in files[:6]]
        projs = [self.project_row(p, sc * 0.9 + self.boost("project:" + p.path)) for p in self.projects
                 if (sc := match(q, p.name)) >= 58]
        hosts = [self.host_row(h, sc * 0.85 + self.boost("host:" + h["key"])) for h in self.hosts
                 if (sc := max(match(q, h["label"]), match(q, h["detail"]))) >= 58]
        groups = [("Apps", sorted(apps, key=lambda r: -r.score)[:6]),
                  ("Projects", sorted(projs, key=lambda r: -r.score)[:4]),
                  ("SSH", sorted(hosts, key=lambda r: -r.score)[:3]), ("Files", files),
                  ("Actions", sorted(acts, key=lambda r: -r.score)[:5])]
        everything = [r for _, g in groups for r in g]
        rows = []
        web = ["Web", R("web", f"Search DuckDuckGo for “{raw}”", "", G["web"], key="web:" + raw, data=raw)]
        top = max(everything, key=lambda r: r.score) if everything else None
        if top is None or top.score < 45:                 # nothing here matches well: the web first
            rows += web
            web = []
        if top is not None:
            rows += ["Top hit" if not rows else "Maybe", top]
            for name, g in groups:
                g = [r for r in g if r is not top]
                if g:
                    rows += [name] + g
        return rows + web

    def site_rows(self, typed):
        """"@" lists the sites, "@yt cats" searches one."""
        key, sep, query = typed.partition(" ")
        if sep and key.lower() in SITES and query.strip():
            name, glyph, _ = SITES[key.lower()]
            return [R("site", f"Search {name} for “{query.strip()}”", "@" + key.lower(), chr(glyph),
                      key=f"site:{key.lower()}:{query.strip()}", data=(key.lower(), query.strip()))]
        k = key.lower()
        return [R("site", name, "@" + s, chr(glyph), data=(s, ""))
                for s, (name, glyph, _) in SITES.items() if not k or s.startswith(k) or name.lower().startswith(k)]

    def fill_pins(self, show):
        while (c := self.pins.get_first_child()) is not None:
            self.pins.remove(c)
        by_id = {a.id: a for a in self.apps}
        apps = [by_id[i] for i in self.state.get("pinned", []) if i in by_id]
        self.pin_buttons = []
        for n, a in enumerate(apps):
            b = Gtk.Button(focusable=False, tooltip_text=f"{a.name}  ·  Ctrl+{n + 1}" if n < 9 else a.name)
            b.add_css_class("pin")
            img = Gtk.Image.new_from_gicon(a.info.get_icon() or Gio.ThemedIcon.new("application-x-executable"))
            img.set_pixel_size(34)
            b.set_child(img)
            b.r = self.app_row(a)
            b.connect("clicked", lambda btn: self.activate(btn))
            right = Gtk.GestureClick(button=3)
            right.connect("pressed", lambda *_, btn=b: self.more(btn.r, btn))
            b.add_controller(right)
            self.pins.append(b)
            self.pin_buttons.append(b)
        self.pins.set_visible(show and bool(apps))

    def select_pin(self, i):
        """The keyboard on the pinned row (Up from the top of the list; Left/Right; Down back)."""
        for b in self.pin_buttons:
            b.remove_css_class("sel")
        if i is None:
            self.pin_sel = None
            if self.results:
                self.list.select_row(self.results[0])
            return
        self.pin_sel = max(0, min(len(self.pin_buttons) - 1, i))
        self.list.unselect_all()
        b = self.pin_buttons[self.pin_sel]
        b.add_css_class("sel")
        self.show_preview(b.r)

    def set_pin(self, app, on):
        pins = [i for i in self.state.get("pinned", []) if i != app.id]
        self.state["pinned"] = pins + [app.id] if on else pins
        save_json(STATE, self.state)
        self.search()

    # ── modes (a chip in the search box): projects, SSH hosts
    def set_chip(self, chip, text="", search=True):
        site = chip[5:] if chip and chip.startswith("site:") else None
        self.chip = chip if chip in CHIPS or site in SITES else None
        if site in SITES:
            name, glyph, _ = SITES[site]
            self.chip_label.set_markup(f'<span font_family="tabler-icons">{chr(glyph)}</span>  {name}')
            self.entry.set_placeholder_text(f"Search {name}…")
        else:
            self.chip_label.set_label(CHIPS.get(self.chip, ""))
            self.entry.set_placeholder_text(PLACEHOLDER.get(self.chip, "Search apps, files, actions…"))
        if self.chip in ("forward", "password") and self.fwd:
            self.chip_label.set_label(f"{CHIPS[self.chip]} · {self.fwd['host']['label']}")
        self.entry.set_visibility(self.chip != "password")
        self.chip_label.set_visible(self.chip is not None)
        self.set_text(text, search)

    def set_text(self, text, search=True):
        """Put text in the box (one search after, not one per keystroke-like change)."""
        self.quiet = True
        self.entry.set_text(text)
        self.entry.set_position(-1)
        self.quiet = False
        if search:
            self.search()

    def chip_from(self, text):
        """The prefix that starts a mode, if text starts with one: (chip, what stays typed)."""
        one = {"=": "calc", "!": "shell", "#": "projects", **({">": "actions"} if HAS_ACTIONS else {}),
               **({"?": "ask"} if HAS_ASK else {})}
        if text[:1] in one:
            return one[text[0]], text[1:].lstrip()
        if text[:1] == "~":
            return "files", text[1:].lstrip("/")           # a path in your home: "~/dev" -> Files, "dev"
        if text[:1] == "/":
            return "files", text                           # from the root: the path stays as typed
        if text.lower().startswith("ssh "):
            return "ssh", text[4:]
        m = re.match(r"^@(\w*) (.*)$", text, re.S)
        if m:
            key = m.group(1).lower()
            if key in ("", "d", "web"):
                return "web", m.group(2)
            if key in SITES:
                return "site:" + key, m.group(2)
        return None, text

    def action_rows(self, q, group=None):
        """The Actions list. Nothing typed: the main list (the "Settings…" and cat entries open
        their own); typing searches everything. In a group's list, only that group."""
        pool = ([a for a in self.actions if palette.group_of(a[0]) == group] if group else
                [a for a in self.actions if not palette.group_of(a[0])] if not q else
                [a for a in self.actions if not a[0].startswith("group:")])
        if not q:
            return [self.action_row(a) for a in pool]
        rows = []
        for a in pool:
            said = match(q, palette.SAYS.get(a[0], ""))
            sc = max(match(q, a[2]), said * 0.7 if said >= 58 else 0)
            if sc:
                rows.append(self.action_row(a, sc + self.boost("action:" + a[0])))
        return sorted(rows, key=lambda r: -r.score)

    def calc_rows(self, expr):
        if not self.calc.ok:
            return [R("calc", "The calculator needs qalc", "pacman -S libqalculate", G["calc"], data=(expr, "", ""))]
        if not expr:
            return [R("calc", "Type a sum or a conversion…", "", G["calc"], data=("", "", ""))]
        if expr not in self.calc_ans:
            self.calc.ask(expr)
            res, err = self.calc_last                  # the last answer, until this one's in
        else:
            res, err = self.calc_ans[expr]
        title = f"= {res}" if res else "…" if not err else "Can't work that out"
        return [R("calc", title, "Enter copies" if res else "", G["calc"], data=(expr, res, err), danger=bool(err and not res))]

    def got_calc(self, expr, res, err):
        self.calc_ans[expr] = (res, err)
        self.calc_last = (res, err)
        s = self.entry.get_text().strip()
        if self.chip == "calc" and s == expr:
            self.search()
        return False

    def path_rows(self, typed):
        path = os.path.expanduser(typed)
        folder, part = (path, "") if path.endswith("/") else os.path.split(path)
        folder = folder or "/"
        rows = []
        try:
            entries = sorted(os.scandir(folder), key=lambda e: (not e.is_dir(), e.name.lower()))
        except OSError:
            return [R("path", "No such folder", tilde(folder), G["folder"], data=None)]
        here = R("path", os.path.basename(folder.rstrip("/")) or "/", "this folder", G["open"],
                 key="file:" + folder.rstrip("/"), data=folder.rstrip("/") or "/")
        p = part.lower()
        for e in entries:
            if (e.name.startswith(".") and not p.startswith(".")) or not e.name.lower().startswith(p):
                continue
            full = os.path.join(folder, e.name)
            rows.append(R("path", e.name + ("/" if e.is_dir() else ""), "", G[file_kind(full)],
                          key="file:" + full, data=full))
            if len(rows) > 80:
                break
        # the folder itself first after a "/", last while a name is being typed (Tab completes that)
        return [here] + rows if not part else rows + [here]
