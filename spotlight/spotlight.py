#!/usr/bin/env python3
"""Spotlight (Super+Space): one search box for apps, files and actions, in a card.

Nothing typed: your pinned apps as a row of icons (Ctrl+1-9; Up from the list reaches them,
Left/Right move), your recent picks, then all apps A to Z. Pin or unpin from an app's options.

One list, ranked together (what you pick often and lately rises; typos and initials match:
"vsc" finds Visual Studio Code). An app that's already open says "Switch to". Prefixes:

  =   calculator: 12*7, 5 ft to cm, 20 usd to inr, 30 °C to °F, x+2=5 (qalc); Enter copies
  >   actions: the command palette (palette.py in the dotfiles): toggles, every bind, actions
  !   run a shell command in a floating terminal
  ~ / a path: browse folders, Tab completes
  ?   ask Claude (hands the question to the Ask Claude card)
  @   search a site: @yt, @gh, @w (Wikipedia), @maps, @r (Reddit), @aw (Arch Wiki), @aur
  #   Projects mode: your git repos (Enter Windsurf, Ctrl+Enter terminal); `--mode projects`
  ssh (and a space)   SSH mode: your hosts with a reachable dot (Enter connect, Ctrl+Enter files);
      `--mode ssh`. Projects and hosts also turn up in the normal search.
  @ (and a space)     Web mode: only DuckDuckGo, its answer and suggestions

Every prefix turns into a chip in the search box as soon as it's typed (Calc, Actions, Shell,
Files, Ask Claude, Web, YouTube..., Projects, SSH); Backspace on an empty box (or Esc) leaves the mode.

The last row searches DuckDuckGo (the first row when nothing here matches well); resting on it
shows DuckDuckGo's instant answer, or Wikipedia's summary, with a picture, and DuckDuckGo's
suggestions under it (nothing is sent while you only type). Ctrl+Enter goes to the first result. The pane on the right previews what's selected (images, a video
frame, a PDF's first page, text and code, a folder's contents); Shift+Space makes it big.

  Nothing typed shows your recent picks: Delete removes one, Clear (beside "Recent") all of them.

  Enter open · Ctrl+Enter the alternative (new window, show in folder, copy expression, keep the
  terminal open) · Tab (or right-click) what else you can do with it · Esc clears the text, then
  the mode, then closes

Runs resident as spotlight.service; `spotlight` toggles it, `spotlight --open TEXT` opens it
with TEXT typed, `--close` closes it. For testing, the socket also
takes "type TEXT", "key NAME [ctrl] [shift]" and "option N" while it's open. If the service isn't running,
it's started first.
"""
import os
import socket
import sys

HOME = os.path.expanduser("~")
SOCK = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "spotlight.sock")
# SPOTLIGHT_PREVIEW=text: a plain window with that typed (for checking the design under
# GDK_BACKEND=broadway); no layer shell, no keyboard grab
PREVIEW = os.environ.get("SPOTLIGHT_PREVIEW")


def client(args):
    """Tell the running Spotlight what to do (no GTK here: this has to be instant)."""
    if args[:1] == ["--open"]:
        msg, text = "open\n" + " ".join(args[1:]), " ".join(args[1:])
    elif args[:1] == ["--close"]:
        msg, text = "close\n", None
    elif args[:1] == ["--mode"]:                            # projects | ssh
        msg, text = "mode\n" + " ".join(args[1:2]), None
    else:
        msg, text = "toggle\n", ""
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        s.sendto(msg.encode(), SOCK)
        return 0
    except OSError:
        if text is None and not msg.startswith("mode"):
            return 0
        # not running (it crashed, or the session just started): start it and ask again
        import subprocess
        import time
        subprocess.run(["systemctl", "--user", "start", "spotlight.service"])
        for _ in range(30):
            time.sleep(0.1)
            try:
                socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM).sendto(
                    (msg if not msg.startswith("toggle") else "open\n").encode(), SOCK)
                return 0
            except OSError:
                pass
        return 1


if __name__ == "__main__" and "--daemon" not in sys.argv and PREVIEW is None:
    sys.exit(client(sys.argv[1:]))

HERE = os.path.dirname(os.path.realpath(__file__))
# Your desktop's shared widget look (theme_css.py, layer_shell.py) when it has one, so Spotlight
# matches the other cards; otherwise the copies here. SPOTLIGHT_THEME_DIR points somewhere else.
THEME_DIR = os.environ.get("SPOTLIGHT_THEME_DIR", os.path.join(HOME, ".config/hypr/scripts"))
sys.path[:0] = ([THEME_DIR] if os.path.isfile(os.path.join(THEME_DIR, "theme_css.py")) else []) + [HERE]
import layer_shell  # noqa: E402   gtk4-layer-shell: preloaded before GTK (layer_shell.py)
if PREVIEW is None:
    layer_shell.preload()

import difflib  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import queue  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import subprocess  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import urllib.parse  # noqa: E402
import urllib.request  # noqa: E402

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

layer_shell.forget()   # programs started from here don't get gtk4-layer-shell preloaded

from apps_lib import count_launch, exec_argv, hypr_exec, load_apps, read_history  # noqa: E402
from projects_lib import ago, scan as scan_projects  # noqa: E402
import ssh_hosts  # noqa: E402
from theme_css import LayerCard, Theme, key_hints, popover_menu  # noqa: E402

# The Actions list (">", Settings…, the cat's list) comes from a command palette script when
# there is one: rofi/scripts/palette.py in the dotfiles, or SPOTLIGHT_ACTIONS. Without it there
# are no actions; everything else works.
ACTIONS = os.environ.get("SPOTLIGHT_ACTIONS", f"{HOME}/.config/rofi/scripts/palette.py")
try:
    sys.path.insert(0, os.path.dirname(ACTIONS))
    import palette  # noqa: E402
except ImportError:
    class palette:  # noqa: N801   the same names, empty
        __file__ = None
        LISTED = os.devnull
        CONFIRM, SAYS = {}, {}
        group_of = staticmethod(lambda entry_id: None)
        run_entry = staticmethod(lambda entry: None)

WIDTH, BODY_H, PANE_W = 860, 460, 330
IDLE_CLOSE = 60                     # open with no input for this long -> close (never keep the keyboard)
STATE = f"{HOME}/.local/state/spotlight.json"            # pinned apps, recent picks and how often
CACHE = f"{HOME}/.cache/spotlight"
FILES = f"{CACHE}/files.txt"                             # the files index, one path per line
FILE_DIRS = ["Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music", "dev", "dotfiles"]
ASK_CLAUDE = f"{HOME}/.config/hypr/scripts/ask-claude.py"
EDITOR = "windsurf"                                      # projects open in it
ASKPASS = os.path.join(HERE, "ssh-askpass.sh")              # hands a typed password to ssh once
# modes: typing the prefix turns into a chip in the search box (Backspace on an empty box leaves it)
CHIPS = {"forward": "Forward a port", "password": "Password", "calc": "Calc", "actions": "Actions", "shell": "Shell", "ask": "Ask Claude", "files": "Files",
         "web": "Web", "projects": "Projects", "ssh": "SSH",
         "settings": "Settings", "cat": "Cat"}                       # and "site:yt" etc. (SITES)
PLACEHOLDER = {"calc": "12*7, 5 ft in cm, 20 usd in inr…", "actions": "Search actions…", "shell": "A command…",
               "ask": "Ask Claude anything…", "files": "A folder in your home (or / for the root)…", "web": "Search the web…", "projects": "Search projects…",
               "ssh": "Search hosts, or user@host to connect…", "settings": "Search settings…", "cat": "Tell the cat…",
               "forward": "8080, or local:remote like 3000:8080", "password": "The password (empty: your key)"}
ASK_FILE = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "ask-claude.question")
DDG = "https://api.duckduckgo.com/?format=json&no_html=1&skip_disambig=1&t=spotlight&q="
DDG_SUGGEST = "https://duckduckgo.com/ac/?type=list&q="
DDG_SEARCH = "https://duckduckgo.com/?q="
WIKI_FIND = "https://en.wikipedia.org/w/api.php?action=opensearch&limit=1&namespace=0&format=json&search="
WIKI_SUMMARY = "https://en.wikipedia.org/api/rest_v1/page/summary/"
UA = {"User-Agent": "spotlight/1.0 (a desktop launcher)"}
# "@yt cats": search a site straight away
SITES = {"yt": ("YouTube", 0xec90, "https://www.youtube.com/results?search_query={}"),
         "gh": ("GitHub", 0xec1c, "https://github.com/search?type=repositories&q={}"),
         "w": ("Wikipedia", 0xfa79, "https://en.wikipedia.org/w/index.php?search={}"),
         "maps": ("Maps", 0xeae9, "https://www.google.com/maps/search/{}"),
         "r": ("Reddit", 0xec8e, "https://www.reddit.com/search/?q={}"),
         "aw": ("Arch Wiki", 0xeb54, "https://wiki.archlinux.org/index.php?search={}"),
         "aur": ("AUR", 0xeaff, "https://aur.archlinux.org/packages?K={}")}

G = {k: chr(v) for k, v in dict(
    search=0xeb1c, calc=0xeb80, terminal=0xebef, web=0xf9e7, ask=0xf6d7, folder=0xeaad, file=0xeaa4,
    photo=0xeb0a, movie=0xeafa, music=0xeafc, pdf=0xfb10, zip=0xed4e, sheet=0xeba1, code=0xea77,
    text=0xeaa2, window=0xefe6, copy=0xea7a, external=0xea99, open=0xfaf7, x=0xeb55, power=0xeb0d,
    history=0xebea, play=0xed46, trash=0xeb41, at=0xea2b, lucky=0xeb78, find=0xfdaa, clear=0xee41,
    pin=0xec9c, unpin=0xed5f, repo=0xf90f, server=0xeb1f, key=0xeac7, fwd=0xea1f, edit=0xea98).items()}
KINDS = [(("png", "jpg", "jpeg", "gif", "webp", "bmp", "avif", "heic", "svg"), "photo"),
         (("mp4", "mkv", "webm", "mov", "avi"), "movie"), (("mp3", "flac", "wav", "ogg", "m4a", "opus"), "music"),
         (("pdf",), "pdf"), (("zip", "tar", "gz", "xz", "zst", "7z", "rar"), "zip"),
         (("xls", "xlsx", "ods", "csv"), "sheet"),
         (("py", "js", "ts", "lua", "sh", "fish", "rs", "go", "c", "h", "cpp", "json", "toml", "yaml", "yml",
           "css", "html", "conf", "ini", "rasi", "jsonc", "service"), "code"),
         (("md", "txt", "log", "rst"), "text")]

CSS = """
.search { padding: 10px 14px; margin: 8px 6px 4px 6px; }
.search-icon { font-family: "tabler-icons"; font-size: 19.2px; color: @text2; }
entry.query, entry.query:focus, entry.query:focus-within {
  background: none; border: none; box-shadow: none; outline: none; min-height: 0; padding: 0;
  font-family: "SF Pro Display"; font-size: var(--size-search); font-weight: 700; color: @fg;
}
entry.query > text > placeholder { color: @text3; font-weight: 400; }
.mode { color: @text3; font-size: var(--size-small); margin-left: 8px; }
.body { border-top: 1px solid @line; border-bottom: 1px solid @line; }
list.results, list.results > row { background: none; }
list.results { padding: 6px 0; }
list.results > row.result {
  border-radius: var(--r-card); padding: 0 10px; margin: 0 6px; outline: none; color: @fg; min-height: 40px;
}
list.results > row.result:hover { background: @hover; }
list.results > row.result:selected { background: @selected; color: @fg; }
.chip { background: @selected; color: @fg; border-radius: var(--r-chip); padding: 2px 9px;
        font-size: 12.5px; font-weight: 500; }
.dot { font-size: 9px; margin-left: 2px; }
.dot.on { color: #6ec882; }
.dot.off { color: @text3; }
.changed { color: @amber; font-size: var(--size-small); }
.pins { padding: 8px 12px 6px 12px; }
button.pin { min-height: 0; min-width: 0; padding: 8px; border-radius: var(--r-card); border: none;
             box-shadow: none; outline: none; background: none; }
button.pin:hover { background: @hover; }
button.pin.sel { background: @selected; }
.sec-btn .glyph { font-size: 13px; color: inherit; min-width: 0; min-height: 0; }
button.sec-btn { min-height: 0; padding: 1px 8px; margin: 0 14px 1px 0; border-radius: var(--r-chip); border: none;
                 box-shadow: none; outline: none; background: none; color: @text3; font-size: var(--size-small); }
button.sec-btn:hover { color: @fg; background: @hover; }
.sec { color: @text3; font-size: var(--size-small); font-weight: 500; padding: 8px 16px 3px 16px; }
.glyph { font-family: "tabler-icons"; font-size: 17.4px; color: @fg; min-width: 24px; min-height: 24px; }
.danger .glyph, .danger .title { color: @red; }
list.results > row.result.danger:selected { background: alpha(@red, 0.16); }
.title { font-size: 14px; }
.meta { color: @text3; font-size: var(--size-small); font-feature-settings: "tnum"; }
.switch { min-width: 26px; min-height: 15px; border-radius: 99px; background: @border; }
.switch.on { background: alpha(@fg, 0.75); }
.knob { min-width: 11px; min-height: 11px; border-radius: 99px; margin: 2px; background: @bg; }
.switch.on .knob { margin-left: 15px; }
.pane { border-left: 1px solid @line; padding: 16px; }
.pv-title { font-size: 15px; font-weight: 600; }
.pv-sub { color: @text2; font-size: 12px; }
.pv-cap { color: @text3; font-size: var(--size-small); }
.pv-big { font-family: "SF Pro Display"; font-size: 26px; font-weight: 600; }
.pv-glyph { font-family: "tabler-icons"; font-size: 46px; color: @text2; }
.pv-code { font-family: "JetBrains Mono", monospace; font-size: 10.5px; color: @text2; background: @fill;
           border-radius: var(--r-chip); padding: 8px 10px; }
.pv-err { color: @red; font-size: 12px; }
.thumb { border-radius: var(--r-chip); }
.pv-acts { border-top: 1px solid @line; padding-top: 6px; margin-top: 8px; }
scrolledwindow.pv-clip, scrolledwindow.pv-clip > viewport { background: none; }
button.pv-act { min-height: 0; padding: 5px 8px; border-radius: var(--r-chip); border: none; box-shadow: none;
                outline: none; background: none; color: @fg; font-size: 12.5px; font-weight: 400; }
button.pv-act:hover { background: @hover; }
.pv-act .item-icon { font-family: "tabler-icons"; font-size: 14.4px; color: @text2; }
.pv-act .item-meta { color: @text3; font-size: var(--size-small); }
.pv-act.danger .item-icon, .pv-act.danger .item-label { color: @red; }
.keys { padding: 8px 0 10px 0; }
"""


# ── small helpers ──────────────────────────────────────────────────────────────

def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def tilde(path):
    return "~" + path[len(HOME):] if path == HOME or path.startswith(HOME + "/") else path


def file_kind(path):
    if os.path.isdir(path):
        return "folder"
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    for exts, kind in KINDS:
        if ext in exts:
            return kind
    return "file"


def size_text(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def run(argv):
    subprocess.Popen(argv, start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def notify(title, body="", icon="edit-copy"):
    run(["notify-send", "-a", "Spotlight", "-i", icon, "-t", "2500",
         "-h", "string:x-canonical-private-synchronous:spotlight", title, body])


def copy(text, what):
    subprocess.run(["wl-copy"], input=text, text=True)
    notify(f"Copied {what}", text)


def hypr(lua):
    run(["hyprctl", "dispatch", lua])


def words_of(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def match(q, text):
    """How well the typed q (lower case) matches text: 0 (no match) to 100."""
    if not q or not text:
        return 0
    t = text.lower()
    if t.startswith(q):
        return 100 - min(len(t) - len(q), 20) * 0.5
    i = t.find(q)
    if i > 0 and not t[i - 1].isalnum():
        return 82                                         # a word starts with it
    ws = words_of(t)
    if len(ws) > 1 and "".join(w[0] for w in ws).startswith(q):
        return 75                                         # initials: vsc -> Visual Studio Code
    if i > 0:
        return 62
    parts = q.split()
    if len(parts) > 1 and all(p in t for p in parts):
        return 58                                         # every word, in any order
    pos, gaps = -1, 0                                     # the letters in order: "frfx" -> Firefox
    for ch in q.replace(" ", ""):
        j = t.find(ch, pos + 1)
        if j < 0:
            break
        gaps += j - pos - 1
        pos = j
    else:
        if gaps <= len(q):                                # close together, not scattered over a sentence
            return max(20, 48 - gaps * 2)
    if len(q) >= 4 and difflib.SequenceMatcher(None, q, t[:len(q) + 1]).ratio() >= 0.75:
        return 18                                         # a typo: "firfox"
    return 0


class R:
    """A result row."""
    __slots__ = ("kind", "title", "meta", "glyph", "gicon", "key", "data", "score", "state", "danger", "dot")

    def __init__(self, kind, title, meta="", glyph="", gicon=None, key="", data=None, score=0.0, state=None,
                 danger=False):
        self.kind, self.title, self.meta, self.glyph, self.gicon = kind, title, meta, glyph, gicon
        self.key, self.data, self.score, self.state, self.danger = key, data, score, state, danger
        self.dot = None                                   # an SSH host: True reachable, False not


# ── the calculator: one resident qalc, answers in a few ms ───────────────────

class Calc:
    END = '"@@end@@"'

    def __init__(self, on_result):
        self.on_result, self.jobs = on_result, queue.Queue()
        self.ok = shutil.which("qalc") is not None
        if self.ok:
            threading.Thread(target=self.work, daemon=True).start()

    def ask(self, expr):
        self.jobs.put(expr)

    @staticmethod
    def plain(expr):
        """Everyday wording to qalc's: "5596 inch in meter" converts (qalc reads a bare "in" as inches,
        so it would multiply), "15% of 2400" multiplies."""
        q = re.sub(r"(\d+(?:\.\d+)?)\s*%\s+of\s+", r"\1% * ", expr.replace("\n", " "))
        if not re.search(r"\s(to|->|→)\s", q):
            m = re.match(r"^(.*\S)\s+(?:in|into|as)\s+([A-Za-z°$€£₹µ][^+*/=^]*)$", q)   # "in <unit>" at the end
            if m:
                q = f"{m.group(1)} to {m.group(2)}"
        return q

    def work(self):
        proc = None
        while True:
            expr = self.jobs.get()
            while not self.jobs.empty():                 # only the latest matters
                expr = self.jobs.get()
            try:
                if proc is None or proc.poll() is not None:
                    proc = subprocess.Popen(["qalc", "-t", "-s", "color 0"], stdin=subprocess.PIPE,
                                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
                q = self.plain(expr)
                proc.stdin.write(q + "\n" + self.END + "\n")
                proc.stdin.flush()
                out = []
                while True:
                    line = proc.stdout.readline()
                    if not line or ("@@end@@" in line and not line.startswith(">")):
                        break
                    out.append(line)
                lines = [re.sub(r"\x1b\[[0-9;]*m", "", ln).strip() for ln in out
                         if ln.strip() and not ln.startswith(">")]
                err = [ln for ln in lines if ln.lower().startswith(("error", "warning"))]
                res = [ln for ln in lines if ln not in err]
                GLib.idle_add(self.on_result, expr, res[-1] if res else "", "; ".join(err))
            except (OSError, ValueError):
                proc = None
                GLib.idle_add(self.on_result, expr, "", "The calculator stopped; try again")


# ── Spotlight ──────────────────────────────────────────────────────────────────

class Spotlight(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="dev.ameyo.Spotlight", flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.apps, self.actions, self.files = [], [], []
        self.state = load_json(STATE, {"recent": [], "count": {}})
        self.pin_sel = None                   # which pinned app the keyboard is on (Up from the list)
        self.chip = None                      # a mode: "projects" / "ssh" (CHIPS)
        self.projects, self.projects_at = [], 0.0
        self.hosts, self.host_on, self.hosts_at = [], {}, 0.0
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
        Gio.AppInfoMonitor.get().connect("changed", lambda *_: self.reload_apps())
        if PREVIEW is not None:
            self.win.set_default_size(WIDTH, BODY_H + 120)
            self.win.add_css_class("layer-card")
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

    def load_files(self):
        try:
            with open(FILES) as f:
                paths = f.read().splitlines()
        except OSError:
            paths = []
        self.files = [(p.rstrip("/"), os.path.basename(p.rstrip("/")).lower()) for p in paths if p]
        self.files_at = time.time()

    def scan_files(self):
        """The files index (a few levels deep in the usual folders, ~0.1 s), kept for next time."""
        dirs = [d for d in FILE_DIRS if os.path.isdir(os.path.join(HOME, d))]
        if not dirs:
            return
        try:
            out = subprocess.run(["fd", ".", *dirs, "--max-depth", "4", "--absolute-path", "--exclude", "node_modules",
                                  "--exclude", ".git", "--exclude", "__pycache__", "--exclude", "target",
                                  "--exclude", ".venv", "--max-results", "12000"], cwd=HOME,
                                 capture_output=True, text=True, timeout=20).stdout
        except (OSError, subprocess.TimeoutExpired):
            return
        os.makedirs(CACHE, exist_ok=True)
        with open(FILES + ".tmp", "w") as f:
            f.write(out)
        os.replace(FILES + ".tmp", FILES)
        GLib.idle_add(lambda: (self.load_files(), False)[1])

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
        data = r.data.id if r.kind == "app" else r.data[0] if r.kind == "project" else \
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
            mode, foot = "", key_hints("Enter", "search", "Ctrl+Enter", "first result", "Shift+Enter",
                                       "ask Claude", "Esc", "close")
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
                "Enter", EDITOR.capitalize(), "Ctrl+Enter", "terminal", "Tab", "more", "Backspace", "all", "Esc", "close")
        elif self.chip == "ssh":
            rows, mode, foot = self.ssh_rows(s.lower()), "", key_hints(
                "Enter", "connect", "Ctrl+Enter", "files", "Tab", "more", "Backspace", "all", "Esc", "close")
        elif not s:
            rows, mode, foot = self.empty(), "", key_hints("=", "calc", ">", "actions", "!", "shell", "~", "files",
                                                          "#", "projects", "ssh", "hosts", "?", "Claude", "@", "web",
                                                          "Esc", "close")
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
                rows.append(self.project_row(next((p for p in self.projects if p[0] == data), (data, 0, "", 0))))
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
        projs = [self.project_row(pr, sc * 0.9 + self.boost("project:" + pr[0])) for pr in self.projects
                 if (sc := match(q, os.path.basename(pr[0]))) >= 58]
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
        one = {"=": "calc", ">": "actions", "!": "shell", "?": "ask", "#": "projects"}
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

    def refresh_projects(self):
        if time.time() - self.projects_at < 60:
            return
        self.projects_at = time.time()

        def work():
            res = scan_projects()
            GLib.idle_add(self.got_projects, res)
        threading.Thread(target=work, daemon=True).start()

    def got_projects(self, res):
        self.projects = res
        if self.win.get_visible() and (self.chip == "projects" or self.entry.get_text().strip()):
            self.search()
        return False

    def refresh_hosts(self):
        self.hosts, self.host_on = ssh_hosts.hosts(), ssh_hosts.status()
        if time.time() - self.hosts_at < 60:
            return
        self.hosts_at = time.time()

        def work(hs):
            res = ssh_hosts.probe_all(hs)
            GLib.idle_add(self.got_hosts, res)
        threading.Thread(target=work, args=(list(self.hosts),), daemon=True).start()

    def got_hosts(self, res):
        self.host_on.update(res)
        if self.win.get_visible() and self.chip == "ssh":
            sel = self.selected()
            self.search()
            for row in self.results:                      # stay on the same host
                if sel and row.r.key == sel.key:
                    self.list.select_row(row)
        return False

    def project_row(self, pr, score=0.0):
        path, t, branch, changed = pr
        meta = " · ".join(x for x in (branch, ago(t) if t else "") if x)
        return R("project", os.path.basename(path), meta, G["repo"], key="project:" + path, data=pr, score=score)

    def project_rows(self, q):
        rows = [self.project_row(pr, match(q, os.path.basename(pr[0])) if q else 0) for pr in self.projects]
        if q:
            rows = sorted((r for r in rows if r.score), key=lambda r: -r.score)
        return rows or ["Looking for git repos under ~/dev…" if not self.projects else "No project matches"]

    def host_row(self, h, score=0.0):
        when = ago(h["when"]) + " ago" if h["when"] else ""
        meta = " · ".join(x for x in ((h["detail"] if h["saved"] else ""), when) if x)
        r = R("host", h["label"], meta, G["server"] if h["saved"] else G["history"], key="host:" + h["key"],
              data=h, score=score)
        r.dot = self.host_on.get(h["key"])
        return r

    def ssh_rows(self, q):
        rows = []
        for pid, spec, dest in ssh_hosts.forwards():
            lport, _, rport = spec.split(":")[0], None, spec.split(":")[-1]
            if not q or match(q, dest):
                rows.append(R("forward", f"localhost:{lport} → {dest}:{rport}", "running · Enter stops it",
                              G["fwd"], data=(pid, spec, dest)))
        hosts = [self.host_row(h, max(match(q, h["label"]), match(q, h["detail"])) if q else 0) for h in self.hosts]
        if q:
            hosts = sorted((r for r in hosts if r.score), key=lambda r: -r.score)
        rows += hosts
        typed = self.entry.get_text().strip()
        new = ssh_hosts.parse("ssh " + typed) if typed and " " not in typed else None
        if new and not any(h["label"].lower() == typed.lower() for h in self.hosts):
            d, port = new
            rows.insert(0, self.host_row(dict(key=f"{d}|{port}", dest=d, port=port, label=typed, saved=False,
                                              detail="a new connection", haskey=False, when=0), 1))
        if not q:
            rows += ["More",
                     R("do", "Copy my public key", os.path.basename(ssh_hosts.PUBKEY), G["key"],
                       data=lambda: copy(open(ssh_hosts.PUBKEY).read().strip(), "your public key")),
                     R("do", "Edit SSH config", "~/.ssh/config", G["edit"], data=lambda: self.edit_ssh_config(""))]
        return rows

    def start_forward(self, host, l, r, pw):
        """ssh -f -N -L l:localhost:r host, in the background (a typed password is handed to ssh
        once through ssh-askpass.sh, from a 0600 file it deletes); the forward is listed at the
        top of the SSH mode, where Enter stops it."""
        def work():
            env, f = dict(os.environ), ""
            if pw:
                fd, f = tempfile.mkstemp(prefix="ssh-menu.", dir=ssh_hosts.RUNTIME)
                os.write(fd, pw.encode())
                os.close(fd)
            env.update(SSH_ASKPASS=ASKPASS, SSH_ASKPASS_REQUIRE="force", SSH_MENU_PW=f)
            spec = f"{l}:localhost:{r}"
            args = self.ssh_args(host)
            try:
                res = subprocess.run(ssh_hosts.FWD + ["-L", spec, *args], env=env, capture_output=True, text=True,
                                     timeout=30, stdin=subprocess.DEVNULL)
                ok, err = res.returncode == 0, res.stderr
            except (OSError, subprocess.TimeoutExpired) as e:
                ok, err = False, str(e)
            if f and os.path.exists(f):
                os.remove(f)
            if not ok:
                notify(f"Couldn't forward port {l}",
                       "\n".join(x for x in err.splitlines() if not x.startswith("Warning"))[-300:], "dialog-warning")
                return
            ssh_hosts.remember(host["dest"], host["port"])
            pid = subprocess.run(["pgrep", "-nf", "^" + " ".join(ssh_hosts.FWD) + f" -L {spec} "],
                                 capture_output=True, text=True).stdout.strip()
            if pid:
                with open(ssh_hosts.FORWARDS, "a") as fh:
                    fh.write(f"{pid}\t{spec}\t{args[-1]}\n")
            act = subprocess.run(["notify-send", "-a", "SSH", "-i", "network-server", "-A", "open=Open in browser",
                                  f"Forwarding localhost:{l} → {host['label']}:{r}",
                                  "Stop it from Spotlight's SSH mode (type ssh and a space)"],
                                 capture_output=True, text=True).stdout.strip()
            if act == "open":
                hypr_exec(["xdg-open", f"http://localhost:{l}"])
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def ssh_args(h):
        return (["-p", h["port"]] if h["port"] else []) + [h["dest"]]

    def ssh_connect(self, h):
        ssh_hosts.remember(h["dest"], h["port"])
        hypr_exec(["kitty", "--title", f"ssh {h['label']}", "sh", "-c",
                   'kitten ssh "$@"; [ $? -eq 255 ] && { printf "\n\033[2mConnection failed · press any key to '
                   'close\033[0m"; read -rn1 _; }', "_", *self.ssh_args(h)])

    def ssh_files(self, h):
        hypr_exec(["dolphin", "--new-window", f"sftp://{h['dest']}" + (f":{h['port']}" if h["port"] else "")])

    @staticmethod
    def edit_ssh_config(alias):
        line = ""
        if alias:
            try:
                for n, ln in enumerate(open(f"{HOME}/.ssh/config"), 1):
                    if re.match(rf"^\s*Host\s+(.*\s)?{re.escape(alias)}(\s|$)", ln, re.I):
                        line = f"+{n}"
                        break
            except OSError:
                pass
        hypr_exec(["kitty", "--title", "ssh config", "nvim", *([line] if line else []), f"{HOME}/.ssh/config"])

    def ask_forward(self, h):
        self.fwd = {"host": h}
        self.set_chip("forward")

    def stop_forward(self, fw):
        pid = fw[0]
        if any(f[0] == pid for f in ssh_hosts.forwards()):     # still our ssh forward
            try:
                os.kill(pid, 15)
                notify("Stopped the port forward", f"localhost:{fw[1].split(':')[0]} → {fw[2]}", "network-wired")
            except OSError:
                pass
        self.search()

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
        t.add_css_class("title")
        box.append(t)
        if r.meta:
            m = Gtk.Label(label=r.meta, ellipsize=Pango.EllipsizeMode.START, max_width_chars=22)
            m.add_css_class("meta")
            box.append(m)
        if r.kind == "project" and r.data[3]:
            c = Gtk.Label(label=f"{r.data[3]} changed")
            c.add_css_class("changed")
            box.append(c)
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
            h = r.data
            self.pv_glyph(G["server"])
            self.pv(h["label"], "pv-title")
            if h["detail"]:
                self.pv(h["detail"], "pv-sub")
            state = {True: "Reachable now", False: "Not reachable now", None: "Behind a jump host (not checked)"}
            self.pv(state[self.host_on.get(h["key"])] if h["key"] in self.host_on else
                    "Not checked" if not h["when"] else "Checking…", "pv-sub")
            self.pv(("Saved in ~/.ssh/config" if h["saved"] else "From your history") +
                    (" · logs in with a key" if h["haskey"] else ""), "pv-cap")
            if h["when"]:
                self.pv(f"Last connected {ago(h['when'])} ago", "pv-cap")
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

    def preview_project(self, r, token):
        path, t, branch, changed = r.data
        self.pv_glyph(G["repo"])
        self.pv(os.path.basename(path), "pv-title")
        self.pv(" · ".join(x for x in (branch, f"{changed} changed" if changed else "clean") if x), "pv-sub")
        self.pv(tilde(path), "pv-cap", ellipsize=Pango.EllipsizeMode.START)
        holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.content.append(holder)

        def work():
            def git(*a):
                try:
                    return subprocess.run(["git", "-C", path, *a], capture_output=True, text=True, timeout=2,
                                          env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"}).stdout.rstrip()
                except (OSError, subprocess.TimeoutExpired):
                    return ""
            last = git("log", "-1", "--format=%s%n%cr")
            files = git("status", "--porcelain").splitlines()[:6]
            readme = ""
            for name in ("README.md", "README", "readme.md"):
                try:
                    text = open(os.path.join(path, name), errors="replace").read(1500).splitlines()
                    readme = "\n".join([ln for ln in text if ln.strip() and not ln.startswith(("[!", "<", "!["))][:4])
                    break
                except OSError:
                    pass
            GLib.idle_add(done, last, files, readme)

        def done(last, files, readme):
            if token != self.pv_token:
                return False
            def lab(text, css):
                x = Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, hexpand=True,
                              max_width_chars=1)
                x.add_css_class(css)
                holder.append(x)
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
            self.pv("No quick answer for this. Shift+Enter asks Claude instead; Enter shows the search results.",
                    "pv-sub")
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

    # ── doing things
    def activate(self, row, alt=False):
        r = getattr(row, "r", None)
        if r is None:
            return
        k = r.kind
        if k == "project":
            path = r.data[0]
            if alt:
                hypr_exec(["kitty", "--directory", path, "--title", os.path.basename(path)])
            else:
                hypr_exec([EDITOR, path])
        elif k == "host":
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
        if shutil.which("dolphin"):
            hypr_exec(["dolphin", "--select", path])
        else:
            hypr_exec(["xdg-open", os.path.dirname(path)])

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
            path, name = r.data[0], os.path.basename(r.data[0])
            e.append((G["code"], f"Open in {EDITOR.capitalize()}", lambda: self.activate(row), "Enter"))
            e.append((G["terminal"], "Open a terminal here", lambda: self.activate(row, alt=True), "Ctrl+Enter"))
            e.append((G["code"], f"{EDITOR.capitalize()} and a terminal",
                      lambda: (hypr_exec([EDITOR, path]), hypr_exec(["kitty", "--directory", path, "--title", name]),
                               self.remember(r), self.close())))
            e.append((G["folder"], "Show in Dolphin", lambda: (hypr_exec(["dolphin", path]), self.close())))
            e.append((G["copy"], "Copy path", lambda: (copy(path, "the path"), self.close())))
        elif k == "host":
            h = r.data
            cmd = "ssh " + " ".join(self.ssh_args(h))
            e.append((G["terminal"], "Connect", lambda: self.activate(row), "Enter"))
            e.append((G["folder"], "Browse files", lambda: self.activate(row, alt=True), "Ctrl+Enter"))
            e.append((G["fwd"], "Forward a port…", lambda: self.ask_forward(h)))
            if not h["haskey"]:
                e.append((G["key"], "Install my key",
                          lambda: (self.run_shell("ssh-copy-id -i " + ssh_hosts.PUBKEY + " " +
                                                  " ".join(self.ssh_args(h)), keep=True), self.close())))
            e.append((G["copy"], "Copy ssh command", lambda: (copy(cmd, "the command"), self.close())))
            if h["saved"]:
                e.append((G["edit"], "Edit in SSH config", lambda: (self.edit_ssh_config(h["dest"]), self.close())))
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
            e.append((G["x"], "Remove from Recent", lambda: self.forget(r.key), "Delete"))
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
            if state & Gdk.ModifierType.SHIFT_MASK and r and r.kind == "web":   # Shift+Enter: ask Claude it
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
        if time.time() - getattr(self, "files_at", 0) > 600:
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


if __name__ == "__main__":
    Spotlight().run([])
