"""The Spotlight card: the window, keys, rows, what Enter does, options. The searching, the
preview pane, projects and SSH, and the files index are mixins in their own files."""
import os
import socket
import subprocess
import threading
import time
import urllib.parse
import urllib.request

import gi
from gi.repository import GLib, Gdk, Gio, Gtk, Pango

import ssh_hosts
from apps_lib import count_launch, exec_argv, hypr_exec, read_history
from theme_css import LayerCard, Theme, key_hints, popover_menu
from actions import palette
from config import (HAS_ASK, REMOTE_EDITOR, ASK_CLAUDE, ASK_FILE, BODY_H, DDG_SEARCH, EDITOR, EDITOR_NAME, FILE_MANAGER, FILE_MANAGER_NAME, HOME, IDLE_CLOSE, PANE_W, PREVIEW,
    SITES, SOCK, STATE, WIDTH)
from common import G, R, copy, hypr, load_json, notify, run, save_json, tilde
from style import CSS
from calc import Calc
from files import FilesMixin
from preview import PreviewMixin
from remote import RemoteMixin
from search import SearchMixin


class Spotlight(SearchMixin, RemoteMixin, PreviewMixin, FilesMixin, Gtk.Application):
    def __init__(self):
        super().__init__(application_id="dev.ameyo.Spotlight", flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.apps, self.actions, self.files = [], [], []
        self.state = load_json(STATE, {"recent": [], "count": {}})
        self.pin_sel = None                   # which pinned app the keyboard is on (Up from the list)
        self.chip = None                      # a mode: "projects" / "ssh" (CHIPS)
        self.projects, self.projects_at = [], 0.0
        self.hosts, self.host_on, self.hosts_at = [], {}, 0.0
        self.ssh_live = {}                    # host key -> pids of the ssh logins open to it
        self.fwd = None                       # a port forward being set up: {"host", "l", "r"}
        self.results, self.rows = [], []
        self.windows = {}                     # lower-case window class -> [client]
        self.calc_ans = {}                    # expr -> (result, error)
        self.calc_last = ("", "")
        self.ddg = {}                         # query -> instant answer (dict) or None while fetching
        self.confirming = None                # an Actions entry that asks first (Shut down)
        self.big = False                      # the preview fills the card (Shift+Space)
        self.pv_token = 0
        self.pv_timer = 0
        self.last_input = 0
        self.menu = None

    # ── setup
    def do_activate(self):
        self.hold()
        self.theme = Theme(CSS)
        self.win = Gtk.ApplicationWindow(application=self, title="Spotlight")
        self.calc = Calc(self.got_calc)
        self.build()
        self.reload_apps()
        if "pinned" not in self.state:        # the first time: your most-opened apps (unpin what you don't want)
            hist = read_history()
            self.state["pinned"] = [a.id for a in sorted(self.apps, key=lambda a: -hist.get(a.id, 0))
                                    if hist.get(a.id)][:8]
            save_json(STATE, self.state)
        self.load_actions()
        self.load_files()
        threading.Thread(target=self.scan_files, daemon=True).start()
        # newly installed / removed apps. Keep the monitor: GIO frees it (and its signal stops)
        # once nothing holds it, so a bare Gio.AppInfoMonitor.get().connect() never fired.
        self.app_monitor = Gio.AppInfoMonitor.get()
        self.app_monitor.connect("changed", lambda *_: self.reload_apps())
        if PREVIEW is not None:
            self.win.set_default_size(WIDTH, BODY_H + 120)
            self.win.add_css_class("layer-card")
            self.listen()
            return self.show(PREVIEW)
        self.card = LayerCard(self.win, "spotlight", self, (WIDTH, BODY_H + 110), on_outside=self.close)
        self.rofi_catch = self.catcher()
        threading.Thread(target=self.watch_rofi, daemon=True).start()
        self.listen()
        GLib.timeout_add_seconds(5, self.idle_check)

    def catcher(self):
        """rofi menus (Wi-Fi, power...) close on a click outside: rofi's own click-to-exit makes its
        surface full-screen (no animation), so this invisible layer sits under an open rofi menu instead."""
        gi.require_version("Gtk4LayerShell", "1.0")
        from gi.repository import Gtk4LayerShell as LS
        w = Gtk.Window(application=self)
        w.add_css_class("layer-card")
        LS.init_for_window(w)
        LS.set_namespace(w, "rofi-backdrop")
        LS.set_layer(w, LS.Layer.TOP)
        LS.set_keyboard_mode(w, LS.KeyboardMode.NONE)
        LS.set_exclusive_zone(w, -1)
        for edge in (LS.Edge.TOP, LS.Edge.BOTTOM, LS.Edge.LEFT, LS.Edge.RIGHT):
            LS.set_anchor(w, edge, True)
        box = Gtk.Box(hexpand=True, vexpand=True)
        box.add_css_class("card-catcher")
        w.set_child(box)
        click = Gtk.GestureClick(button=0)
        click.connect("released", lambda *_: (w.set_visible(False), run(["pkill", "-x", "rofi"])))
        w.add_controller(click)
        return w

    def watch_rofi(self):
        """Hyprland's event socket: put the catcher up while a rofi menu is open."""
        path = (f"{os.environ.get('XDG_RUNTIME_DIR')}/hypr/{os.environ.get('HYPRLAND_INSTANCE_SIGNATURE')}"
                "/.socket2.sock")
        while True:
            try:
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.connect(path)
                buf = b""
                while data := s.recv(4096):
                    buf += data
                    *lines, buf = buf.split(b"\n")
                    for ln in lines:
                        if ln == b"openlayer>>rofi":
                            GLib.idle_add(self.rofi_catch.present)
                        elif ln == b"closelayer>>rofi":
                            GLib.idle_add(self.rofi_catch.set_visible, False)
            except OSError:
                pass
            time.sleep(2)

    def listen(self):
        """The socket spotlight.py (Super+Space, the hot corner) talks to."""
        try:
            os.unlink(SOCK)
        except OSError:
            pass
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.sock.bind(SOCK)
        GLib.io_add_watch(GLib.IOChannel.unix_new(self.sock.fileno()), GLib.PRIORITY_DEFAULT,
                          GLib.IOCondition.IN, self.on_message)

    def on_message(self, *_):
        cmd, _, text = self.sock.recv(65536).decode(errors="replace").partition("\n")
        if cmd == "toggle":
            self.close() if self.win.get_visible() else self.show("")
        elif cmd == "mode":
            self.show("", chip=text.strip())
        elif cmd == "open":
            self.show(text)
        elif cmd == "close":
            self.close()
        elif cmd == "key" and self.win.get_visible():      # testing: press a key in it ("key Down ctrl")
            name, *mods = text.split()
            state = Gdk.ModifierType(0)
            for m in mods:
                state |= {"ctrl": Gdk.ModifierType.CONTROL_MASK, "shift": Gdk.ModifierType.SHIFT_MASK}[m]
            self.on_key(None, Gdk.keyval_from_name(name), 0, state)
        elif cmd == "option" and self.win.get_visible():   # testing: run the selected row's Nth option
            r, t = self.selected(), self.target()
            opts = self.options(r, t) if r and t else []
            n = int(text or 0)
            if n < len(opts):
                opts[n][2]()
        elif cmd == "type" and self.win.get_visible():     # testing: replace what's typed
            self.entry.set_text(text)
            self.entry.set_position(-1)
        return True

    def build(self):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=WIDTH)
        card.add_css_class("card")
        card.set_overflow(Gtk.Overflow.HIDDEN)
        self.win.set_child(card)

        search = Gtk.Box(spacing=10)
        search.add_css_class("search")
        icon = Gtk.Label(label=G["search"], valign=Gtk.Align.CENTER)
        icon.add_css_class("search-icon")
        search.append(icon)
        self.entry = Gtk.Entry(hexpand=True, placeholder_text="Search apps, files, actions…")
        self.entry.add_css_class("query")
        self.quiet = False                                # set while the code itself changes the text
        self.entry.connect("changed", lambda *_: None if self.quiet else self.search())
        search.append(self.entry)
        self.chip_label = Gtk.Label(valign=Gtk.Align.CENTER, visible=False)
        self.chip_label.add_css_class("chip")
        search.insert_child_after(self.chip_label, icon)
        self.mode = Gtk.Label(valign=Gtk.Align.CENTER)
        self.mode.add_css_class("mode")
        search.append(self.mode)
        card.append(search)

        body = Gtk.Box(height_request=BODY_H)
        body.add_css_class("body")
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=True)
        self.list.add_css_class("results")
        self.list.connect("row-activated", lambda _l, row: self.activate(row))
        self.list.connect("row-selected", lambda _l, row: self.on_selected(row))
        right = Gtk.GestureClick(button=3)
        right.connect("pressed", self.on_right_click)
        self.list.add_controller(right)
        self.scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.scroll.set_child(self.list)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        self.pins = Gtk.Box(spacing=4)                    # pinned apps: a row of icons, when nothing's typed
        self.pins.add_css_class("pins")
        left.append(self.pins)
        left.append(self.scroll)
        self.left = left
        body.append(left)
        self.pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.pane.add_css_class("pane")
        # a fixed box: whatever the preview holds (a long answer, a big picture), the card keeps its size
        self.pane_box = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                           vscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                           propagate_natural_width=False, propagate_natural_height=False,
                                           width_request=PANE_W, min_content_height=BODY_H,
                                           max_content_height=BODY_H, hexpand=False, child=self.pane)
        body.append(self.pane_box)
        card.append(body)

        self.foot = Gtk.Label(xalign=0.5, ellipsize=Pango.EllipsizeMode.END)
        self.foot.add_css_class("keys")
        card.append(self.foot)

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key)
        self.win.add_controller(keys)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda *_: self.touch())
        self.win.add_controller(motion)

    def show_confirm(self):
        a = self.confirming
        self.mode.set_label("")
        self.foot.set_label(key_hints("Enter", "confirm", "Esc", "cancel"))
        self.fill([palette.CONFIRM[a[0]],
                   R("confirm", a[2], "", a[1], data=a, danger=True),
                   R("cancel", "Cancel", "", G["x"])])

    # ── the list
    def fill(self, rows):
        self.list.remove_all()
        self.results = []
        self.fill_token = getattr(self, "fill_token", 0) + 1
        first = self.add_rows(rows[:40])
        if len(rows) > 40:                                # the rest once the card is on screen
            GLib.idle_add(self.fill_more, rows[40:], self.fill_token, priority=GLib.PRIORITY_LOW)
        if first:
            self.list.select_row(first)
        else:
            self.show_preview(None)
        self.scroll.get_vadjustment().set_value(0)

    def fill_more(self, rows, token):
        if token != self.fill_token:                      # the list changed meanwhile
            return False
        self.add_rows(rows[:40])
        if len(rows) > 40:
            GLib.idle_add(self.fill_more, rows[40:], token, priority=GLib.PRIORITY_LOW)
        return False

    def add_rows(self, rows):
        first = None
        for r in rows:
            if isinstance(r, str):                       # a section header
                head = Gtk.Box()
                lab = Gtk.Label(label=r, xalign=0, hexpand=True)
                lab.add_css_class("sec")
                head.append(lab)
                if r == "Recent":                        # the whole list's own button, beside its name
                    b = Gtk.Button(focusable=False, valign=Gtk.Align.END, tooltip_text="Clear the recent list")
                    inner = Gtk.Box(spacing=5)
                    g = Gtk.Label(label=G["clear"])
                    g.add_css_class("glyph")
                    inner.append(g)
                    inner.append(Gtk.Label(label="Clear"))
                    b.set_child(inner)
                    b.add_css_class("sec-btn")
                    b.set_cursor(Gdk.Cursor.new_from_name("pointer"))
                    b.connect("clicked", lambda *_: self.clear_recent())
                    head.append(b)
                row = Gtk.ListBoxRow(selectable=False, activatable=False, child=head)
                self.list.append(row)
                continue
            row = Gtk.ListBoxRow(child=self.row_widget(r))
            row.add_css_class("result")
            if r.danger:
                row.add_css_class("danger")
            row.r = r
            self.list.append(row)
            self.results.append(row)
            first = first or row
        return first

    @staticmethod
    def row_widget(r):
        box = Gtk.Box(spacing=12)
        if r.gicon:
            img = Gtk.Image.new_from_gicon(r.gicon)
            img.set_pixel_size(24)
            box.append(img)
        else:
            g = Gtk.Label(label=r.glyph or G["file"])
            g.add_css_class("glyph")
            box.append(g)
        t = Gtk.Label(label=r.title, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        if r.pre:
            t.set_markup(f'<span alpha="45%">{GLib.markup_escape_text(r.pre)}</span>{GLib.markup_escape_text(r.title)}')
        t.add_css_class("title")
        box.append(t)
        for glyph, text, css in r.tags:                 # a project: its branch, commits to push, changes
            tag = Gtk.Box(spacing=3, valign=Gtk.Align.CENTER)
            tag.add_css_class("tag")
            if css:
                tag.add_css_class(css)
            if glyph:
                tag.append(Gtk.Label(label=glyph, css_classes=["tag-glyph"]))
            if text:                                    # a branch's end says more: …forge-debloat
                tag.append(Gtk.Label(label=text, ellipsize=Pango.EllipsizeMode.START, max_width_chars=16))
            box.append(tag)
        if r.meta:
            m = Gtk.Label(label=r.meta, ellipsize=Pango.EllipsizeMode.START, max_width_chars=22)
            m.add_css_class("meta")
            box.append(m)
        if r.dot is not None:
            d = Gtk.Label(label="●", tooltip_text="reachable" if r.dot else "not reachable")
            d.add_css_class("dot")
            d.add_css_class("on" if r.dot else "off")
            box.append(d)
        if r.state is not None:                         # an on/off toggle: a small switch
            sw = Gtk.Box(valign=Gtk.Align.CENTER, hexpand=False, halign=Gtk.Align.END)
            sw.add_css_class("switch")
            if r.state:
                sw.add_css_class("on")
            knob = Gtk.Box(valign=Gtk.Align.CENTER)
            knob.add_css_class("knob")
            sw.append(knob)
            box.append(sw)
        return box

    def target(self):
        """The row (or pinned button) the keyboard is on."""
        if self.pin_sel is not None and self.pin_sel < len(self.pin_buttons):
            return self.pin_buttons[self.pin_sel]
        return self.list.get_selected_row()

    def selected(self):
        t = self.target()
        return getattr(t, "r", None) if t else None

    def move(self, step):
        if not self.results:
            return
        row = self.list.get_selected_row()
        i = self.results.index(row) if row in self.results else -1
        i = max(0, min(len(self.results) - 1, i + step))
        self.list.select_row(self.results[i])
        GLib.idle_add(self.scroll_to, self.results[i])

    def scroll_to(self, row):
        ok, rect = row.compute_bounds(self.list)
        if ok:
            adj = self.scroll.get_vadjustment()
            y, h = rect.get_y(), rect.get_height()
            if y < adj.get_value() + 4:
                adj.set_value(max(0, y - 28 if row is self.results[0] else y - 4))
            elif y + h > adj.get_value() + adj.get_page_size() - 4:
                adj.set_value(y + h - adj.get_page_size() + 4)
        return False

    def on_selected(self, row):
        if row is None and self.pin_sel is not None:         # the list let go for the pinned row: its preview stays
            return
        if row is not None and self.pin_sel is not None:   # the mouse picked a row: off the pinned row
            for b in self.pin_buttons:
                b.remove_css_class("sel")
            self.pin_sel = None
        r = getattr(row, "r", None) if row else None
        # a short pause before the preview: scrolling fast through the list never waits on it
        if self.pv_timer:
            GLib.source_remove(self.pv_timer)
        self.pv_timer = GLib.timeout_add(450 if r and r.kind == "web" else 70, self.preview_later, r)

    # ── doing things
    def activate(self, row, alt=False):
        r = getattr(row, "r", None)
        if r is None:
            return
        k = r.kind
        if k == "project":
            path = r.data.path
            if alt:
                hypr_exec(["kitty", "--directory", path, "--title", os.path.basename(path)])
            else:
                hypr_exec([EDITOR, path])
        elif k == "host":
            win = None if alt else self.ssh_window(r.data)
            if win:                                         # already logged in there: that window
                hypr(f'hl.dsp.focus({{ window = "address:{win["address"]}" }})')
            else:
                self.ssh_files(r.data) if alt else self.ssh_connect(r.data)
        elif k == "forward":
            return self.stop_forward(r.data)
        elif k == "fwdgo":
            l, rp = r.data
            self.fwd.update(l=l, r=rp)
            if self.chip == "forward" and not self.fwd["host"]["haskey"]:
                return self.set_chip("password")            # a host without a key in the config: ask first
            pw = self.entry.get_text() if self.chip == "password" else ""
            self.start_forward(self.fwd["host"], l, rp, pw)
            self.entry.set_text("")
            self.fwd = None
            return self.close()
        elif k == "do":
            r.data()
            return self.close()
        elif k == "app":
            wins = self.windows_of(r.data)
            if wins and not alt:
                hypr(f'hl.dsp.focus({{ window = "address:{wins[0]["address"]}" }})')
            else:
                cmd = exec_argv(r.data)
                if cmd:
                    hypr_exec(cmd[0], cmd[1])
                    count_launch(r.data.id)
        elif k in ("file", "folder") or (k == "path" and r.data):
            if alt and k == "path" and os.path.isdir(r.data):
                hypr_exec(["kitty", "--directory", r.data])
            elif alt:
                self.show_in_folder(r.data)
            else:
                hypr_exec(["xdg-open", r.data])
            if k == "path":
                r = self.file_row(r.data)
        elif k == "action":
            if r.data[0].startswith("group:"):              # "Settings…", the cat's: their own list
                return self.set_chip(r.data[0][6:])
            if r.data[0] in palette.CONFIRM:
                self.confirming = r.data
                return self.show_confirm()
            palette.run_entry(r.data)
        elif k == "confirm":
            palette.run_entry(r.data)
            self.confirming = None
        elif k == "cancel":
            self.confirming = None
            return self.search()
        elif k == "calc":
            expr, res, _ = r.data
            if not res:
                return
            copy(f"{expr} = {res}" if alt else res, "the sum" if alt else "the answer")
        elif k == "shell":
            if not r.data:
                return
            self.run_shell(r.data, keep=alt)
        elif k == "ask":
            if not r.data:
                return
            self.ask_claude(r.data)
        elif k == "web":
            # Ctrl+Enter: straight to the first result (DuckDuckGo's "\\" search)
            hypr_exec(["xdg-open", DDG_SEARCH + urllib.parse.quote(("\\" if alt else "") + r.data)])
            if r.meta == "suggestion":
                r = R("web", r.title, "", G["web"], key="web:" + r.data, data=r.data)
        elif k == "site":
            site, query = r.data
            if not query:                                  # a site picked from the list: its chip
                return self.set_chip("site:" + site)
            hypr_exec(["xdg-open", SITES[site][2].format(urllib.parse.quote(query))])
        else:
            return
        self.remember(r)
        self.close()

    @staticmethod
    def show_in_folder(path):
        """The file's folder in the file manager, with the file selected where it can do that."""
        name = os.path.basename(FILE_MANAGER)
        if name in ("dolphin", "nautilus"):
            hypr_exec([FILE_MANAGER, "--select", path])
        elif name == "nemo":
            hypr_exec([FILE_MANAGER, path])
        else:
            hypr_exec([FILE_MANAGER, os.path.dirname(path)])

    @staticmethod
    def run_shell(cmd, keep):
        """In a floating terminal (the spotlight-shell window rule), in your shell; it stays open
        when the command fails (or always, with keep) so you can read what it said."""
        shell = os.environ.get("SHELL", "/bin/sh")
        wrap = ('"$0" -c "$1"; s=$?; if [ $s -ne 0 ] || [ "$2" = 1 ]; then '
                'printf "\\n\\033[2m[exit %s] Enter closes\\033[0m" "$s"; read _; fi')
        hypr_exec(["kitty", "--class", "spotlight-shell", "--title", f"! {cmd}", "-o", "confirm_os_window_close=0",
                   "sh", "-c", wrap,
                   shell, cmd, "1" if keep else "0"], HOME)

    @staticmethod
    def ask_claude(q):
        """Hand the question to the resident Ask Claude card (SIGUSR2 + a hand-over file); a
        one-off card when the service isn't running."""
        with open(ASK_FILE, "w") as f:
            f.write(q)
        ok = subprocess.run(["systemctl", "--user", "kill", "-s", "USR2", "ask-claude.service"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        if not ok:
            os.remove(ASK_FILE)
            hypr_exec([ASK_CLAUDE, "--ask", q])

    def typed_path(self):
        """The Files mode's path: what's typed is in your home, unless it starts with "/"."""
        t = self.entry.get_text().strip()
        return t if t.startswith("/") else "~/" + t

    def complete(self):
        """Tab in a path: the selected entry's path (in your home: without the "~/")."""
        r = self.selected()
        if not r or r.kind != "path" or not r.data or r.meta == "this folder":
            return
        new = r.data + ("/" if os.path.isdir(r.data) else "")
        if not self.entry.get_text().strip().startswith("/") and new.startswith(HOME + "/"):
            new = new[len(HOME) + 1:]
        self.entry.set_text(new)
        self.entry.set_position(-1)

    def options(self, r, row):
        """What you can do with a row: (glyph, label, callback, key, danger). Tab, a right-click and
        the foot of the preview all show this list."""
        e = []
        k = r.kind
        if k == "project":
            path, name = r.data.path, r.data.name
            e.append((G["code"], f"Open in {EDITOR_NAME}", lambda: self.activate(row), "Enter"))
            e.append((G["terminal"], "Open a terminal here", lambda: self.activate(row, alt=True), "Ctrl+Enter"))
            e.append((G["code"], f"{EDITOR_NAME} and a terminal",
                      lambda: (hypr_exec([EDITOR, path]), hypr_exec(["kitty", "--directory", path, "--title", name]),
                               self.remember(r), self.close())))
            e.append((G["folder"], f"Show in {FILE_MANAGER_NAME}", lambda: (hypr_exec([FILE_MANAGER, path]), self.close())))
            e.append((G["copy"], "Copy path", lambda: (copy(path, "the path"), self.close())))
        elif k == "host":
            h = r.data
            cmd = "ssh " + " ".join(self.ssh_args(h))
            if self.ssh_live.get(h["key"]) and self.ssh_window(h):
                e.append((G["window"], "Switch to it", lambda: self.activate(row), "Enter"))
                e.append((G["terminal"], "New session", lambda: (self.ssh_connect(h), self.remember(r), self.close())))
            else:
                e.append((G["terminal"], "Connect", lambda: self.activate(row), "Enter"))
            e.append((G["folder"], "Browse files", lambda: self.activate(row, alt=True), "Ctrl+Enter"))
            if REMOTE_EDITOR and (h["saved"] or not h["port"]):
                e.append((G["code"], f"Open in {EDITOR_NAME} (remote)",
                          lambda: (self.ssh_remote_editor(h), self.remember(r), self.close())))
            if not h["saved"] and h["when"]:              # from the history
                e.append((G["save"], "Save to SSH config", lambda: (self.ssh_save(h), self.close())))
            e.append((G["fwd"], "Forward a port…", lambda: self.ask_forward(h)))
            if not h["haskey"]:
                e.append((G["key"], "Install my key",
                          lambda: (self.run_shell("ssh-copy-id -i " + ssh_hosts.PUBKEY + " " +
                                                  " ".join(self.ssh_args(h)), keep=True), self.close())))
            e.append((G["copy"], "Copy ssh command", lambda: (copy(cmd, "the command"), self.close())))
            if h["saved"]:
                e.append((G["edit"], "Edit in SSH config", lambda: (self.edit_ssh_config(h["dest"]), self.close())))
            elif h["when"]:
                e.append((G["trash"], "Forget", lambda: self.ssh_forget(h), "", True))
        elif k == "forward":
            e.append((G["x"], "Stop it", lambda: self.activate(row), "Enter", True))
        elif k == "app":
            a = r.data
            wins = self.windows_of(a)
            if wins:
                e.append((G["window"], "Switch to it", lambda: self.activate(row), "Enter"))
                e.append((G["window"], "Open a new window", lambda: self.activate(row, alt=True), "Ctrl+Enter"))
            else:
                e.append((G["open"], "Open", lambda: self.activate(row), "Enter"))
            for act in a.info.list_actions():
                name = a.info.get_action_name(act)
                e.append((G["play"], name, lambda act=act: self.app_action(a, act)))
            pinned = a.id in self.state.get("pinned", [])
            e.append((G["unpin"] if pinned else G["pin"], "Unpin" if pinned else "Pin to the top",
                      lambda: self.set_pin(a, not pinned)))
            if wins:
                e.append((G["x"], f"Close its window{'s' * (len(wins) > 1)}", lambda: self.close_windows(wins),
                          "", True))
        elif k in ("file", "folder", "path") and r.data:
            p = r.data
            is_dir = os.path.isdir(p)
            e.append((G["open"], "Open", lambda: self.activate(row), "Enter"))
            if k == "path" and is_dir:
                e.append((G["terminal"], "Open a terminal here", lambda: self.activate(row, alt=True), "Ctrl+Enter"))
                e.append((G["folder"], "Show in folder", lambda: (self.show_in_folder(p), self.close())))
            else:
                e.append((G["folder"], "Show in folder", lambda: self.activate(row, alt=True), "Ctrl+Enter"))
            if not is_dir:
                ctype, _ = Gio.content_type_guess(p, None)
                default = Gio.AppInfo.get_default_for_type(ctype, False)
                for info in Gio.AppInfo.get_all_for_type(ctype)[:4]:
                    if default and info.get_id() == default.get_id():
                        continue
                    e.append((G["external"], f"Open with {info.get_display_name()}",
                              lambda info=info: self.open_with(info, p)))
            e.append((G["copy"], "Copy path", lambda: (copy(p, "the path"), self.close())))
            if not (k == "path" and is_dir):
                e.append((G["terminal"], "Open a terminal here",
                          lambda: (hypr_exec(["kitty", "--directory", p if is_dir else os.path.dirname(p)]),
                                   self.close())))
            e.append((G["trash"], "Move to the bin", lambda: self.trash(p), "", True))
        elif k == "action":
            e.append((r.glyph, "Run", lambda: self.activate(row), "Enter", r.danger))
            e.append((G["copy"], "Copy its command", lambda: (copy(r.data[4], "the command"), self.close())))
        elif k == "web":
            ans = self.ddg.get(r.data) or {}
            e.append((G["web"], "Search DuckDuckGo", lambda: self.activate(row), "Enter"))
            e.append((G["lucky"], "Go to the first result", lambda: self.activate(row, alt=True), "Ctrl+Enter"))
            if HAS_ASK:
                e.append((G["ask"], "Ask Claude", lambda: (self.ask_claude(r.data), self.close()), "Shift+Enter"))
            if ans.get("url"):
                e.append((G["external"], f"Open on {ans.get('source') or 'the source'}",
                          lambda: (hypr_exec(["xdg-open", ans["url"]]), self.close())))
            e.append((G["copy"], "Copy the search", lambda: (copy(r.data, "the search"), self.close())))
        elif k == "site" and r.data[1]:
            e.append((r.glyph, f"Search {SITES[r.data[0]][0]}", lambda: self.activate(row), "Enter"))
        elif k == "calc" and r.data[1]:
            e.append((G["copy"], "Copy the answer", lambda: self.activate(row), "Enter"))
            e.append((G["copy"], "Copy with the sum", lambda: self.activate(row, alt=True), "Ctrl+Enter"))
        elif k == "shell" and r.data:
            e.append((G["terminal"], "Run", lambda: self.activate(row), "Enter"))
            e.append((G["terminal"], "Run and keep it open", lambda: self.activate(row, alt=True), "Ctrl+Enter"))
        elif k == "ask" and r.data:
            e.append((G["ask"], "Ask Claude", lambda: self.activate(row), "Enter"))
        if not self.entry.get_text().strip() and any(x["key"] == r.key for x in self.state["recent"]):
            e.append((G["x"], "Remove from Recent", lambda: self.forget(r.key), "Delete", True))
        return e

    def forget(self, key):
        """Take one pick off the Recent list (Delete on it)."""
        self.state["recent"] = [x for x in self.state["recent"] if x["key"] != key]
        save_json(STATE, self.state)
        self.search()

    def clear_recent(self):
        """Empty the Recent list. How often you picked things (their ranking boost) is kept."""
        self.state["recent"] = []
        save_json(STATE, self.state)
        notify("Cleared Spotlight's recent list", "", "edit-clear-history")
        self.search()

    def more(self, r, row):
        """Tab / right-click: the row's options as a menu."""
        e = self.options(r, row)
        if not e:
            return
        at = (row.get_width() // 2, row.get_height()) if row in self.pin_buttons else (160, row.get_height())
        self.menu = popover_menu(row, e, at=at)
        self.menu.connect("closed", lambda *_: (setattr(self, "menu", None), self.entry.grab_focus()))

    def app_action(self, a, act):
        cmd = exec_argv(a, act)
        if cmd:
            hypr_exec(cmd[0], cmd[1])
        self.close()

    def open_with(self, info, path):
        info.launch([Gio.File.new_for_path(path)], None)
        self.close()

    def close_windows(self, wins):
        for c in wins:
            hypr(f'hl.dsp.window.close({{ window = "address:{c["address"]}" }})')
        self.close()

    def trash(self, path):
        try:
            Gio.File.new_for_path(path).trash(None)
            notify("Moved to the bin", tilde(path), "user-trash")
        except GLib.Error as err:
            notify("Couldn't move it to the bin", err.message, "dialog-warning")
        self.files = [f for f in self.files if f[0] != path]
        self.search()

    def on_right_click(self, gesture, _n, _x, y):
        row = self.list.get_row_at_y(int(y))
        if row is not None and getattr(row, "r", None):
            self.list.select_row(row)
            self.more(row.r, row)

    # ── keys
    def on_key(self, _c, keyval, _code, state):
        self.touch()
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        if self.menu:
            return False
        if keyval == Gdk.KEY_BackSpace and self.chip and not self.entry.get_text():
            self.set_chip("ssh" if self.chip in ("forward", "password") else
                          "actions" if self.chip in ("settings", "cat") else None)
            return True
        if keyval == Gdk.KEY_Escape and self.chip == "password":
            self.entry.set_text("")                       # a password never stays in the box
            self.fwd = None
            self.set_chip("ssh")
            return True
        if keyval == Gdk.KEY_Escape:
            if self.big:
                self.big = False
                self.show_preview(self.selected())
            elif self.confirming:
                self.confirming = None
                self.search()
            elif self.entry.get_text():
                self.entry.set_text("")
            elif self.chip in ("forward", "password"):     # a forward being set up: back to the hosts
                self.fwd = None
                self.set_chip("ssh")
            elif self.chip:                               # then the mode
                self.set_chip(None)
            else:
                self.close()
            return True
        if ctrl and Gdk.KEY_1 <= keyval <= Gdk.KEY_9 and not self.entry.get_text():
            i = keyval - Gdk.KEY_1                            # Ctrl+1-9: the pinned apps
            if i < len(self.pin_buttons):
                self.activate(self.pin_buttons[i])
            return True
        if self.pin_sel is not None:
            if keyval in (Gdk.KEY_Left, Gdk.KEY_Right):
                self.select_pin(self.pin_sel + (1 if keyval == Gdk.KEY_Right else -1))
                return True
            if keyval == Gdk.KEY_Down:
                self.select_pin(None)
                return True
            if keyval == Gdk.KEY_Up:
                return True
        elif keyval == Gdk.KEY_Up and self.pins.get_visible() and self.pin_buttons and (
                not self.results or self.list.get_selected_row() is self.results[0]):
            self.select_pin(0)
            return True
        if keyval in (Gdk.KEY_Down, Gdk.KEY_Up, Gdk.KEY_Page_Down, Gdk.KEY_Page_Up):
            self.move({Gdk.KEY_Down: 1, Gdk.KEY_Up: -1, Gdk.KEY_Page_Down: 6, Gdk.KEY_Page_Up: -6}[keyval])
            return True
        if keyval in (Gdk.KEY_n, Gdk.KEY_p, Gdk.KEY_j, Gdk.KEY_k) and ctrl:
            self.move(1 if keyval in (Gdk.KEY_n, Gdk.KEY_j) else -1)
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            r = self.selected()
            if state & Gdk.ModifierType.SHIFT_MASK and r and r.kind == "web" and HAS_ASK:   # Shift+Enter: ask Claude it
                self.ask_claude(r.data)
                return self.close() or True
            self.activate(self.target(), alt=ctrl)
            return True
        if keyval in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab, Gdk.KEY_Menu):
            r = self.selected()
            if r and r.kind == "path" and keyval != Gdk.KEY_Menu:
                self.complete()
            elif r and r.kind == "site" and not r.data[1] and keyval != Gdk.KEY_Menu:
                self.activate(self.list.get_selected_row())
            elif r:
                self.more(r, self.target())
            return True
        if keyval == Gdk.KEY_Delete and not self.entry.get_text():
            r = self.selected()
            if r and any(x["key"] == r.key for x in self.state["recent"]):
                self.forget(r.key)
                return True
        if keyval == Gdk.KEY_space and shift:
            r = self.selected()
            if r and r.kind in ("file", "folder", "path", "web", "app"):
                self.big = not self.big
                self.show_preview(r)
                return True
        return False

    # ── show / hide
    def show(self, text, chip=None):
        self.theme.load()                                 # a new wallpaper's colours
        self.confirming, self.big = None, False
        self.read_windows()
        self.refresh_projects()
        self.refresh_hosts()
        self.chip = None
        self.set_chip(chip, search=False)
        self.set_text(text)
        if PREVIEW is not None:
            self.win.present()
        else:
            self.card.show()
        self.entry.grab_focus()
        self.refresh_actions()
        if self.files_stale():
            threading.Thread(target=self.scan_files, daemon=True).start()

    def close(self):
        if self.menu:
            self.menu.popdown()
        if PREVIEW is not None:
            return self.quit()
        self.card.hide()
        self.confirming = None
        if self.chip == "password":                       # a password never waits in the box
            self.entry.set_text("")
        self.fwd = None

    def touch(self):
        self.last_input = time.monotonic()

    def idle_check(self):
        if self.win.get_visible() and time.monotonic() - self.last_input > IDLE_CLOSE:
            self.close()
        return True
