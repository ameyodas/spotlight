"""Small helpers and the row type shared by the parts of Spotlight."""
import difflib
import json
import os
import re
import subprocess

from config import HOME


G = {k: chr(v) for k, v in dict(
    search=0xeb1c, calc=0xeb80, terminal=0xebef, web=0xf9e7, ask=0xf6d7, folder=0xeaad, file=0xeaa4,
    photo=0xeb0a, movie=0xeafa, music=0xeafc, pdf=0xfb10, zip=0xed4e, sheet=0xeba1, code=0xea77,
    text=0xeaa2, window=0xefe6, copy=0xea7a, external=0xea99, open=0xfaf7, x=0xeb55, power=0xeb0d,
    history=0xebea, play=0xed46, trash=0xeb41, at=0xea2b, lucky=0xeb78, find=0xfdaa, clear=0xee41,
    pin=0xec9c, unpin=0xed5f, repo=0xebcc, server=0xeb1f, host=0xfc78, live=0xf00a, jump=0xeb17, save=0xeb62, key=0xeac7, fwd=0xea1f, edit=0xea98,
    branch=0xeab2, ahead=0xea1d, behind=0xea1a, diff=0xecf1, git=0xef6f,
    # what a project is built with (projects_lib.stack); Lua is a moon, Java a coffee, Ruby a diamond
    python=0xed01, typescript=0xf5f1, javascript=0xef0c, react=0xf34c, nextjs=0xf0dd, vue=0xf0e0,
    svelte=0xf0df, astro=0xfdb9, nuxt=0xf0de, angular=0xef6b, solid=0xf5ee, deno=0xf24f, django=0xf349,
    rust=0xfa53, go=0xf78d, flutter=0xf395, kotlin=0xed6d, swift=0xfa55, cpp=0xf5fe, c=0xec52, csharp=0xf003,
    php=0xef72, terraform=0xfa56, html=0xed6c, css=0xed6b, lua=0xeaf8, java=0xef0e, ruby=0xeb65,
    shell=0xebef, notebook=0xeb96, latex=0xeeb2, database=0xea88, docs=0xea39, dotfiles=0xf9b0).items()}
KINDS = [(("png", "jpg", "jpeg", "gif", "webp", "bmp", "avif", "heic", "svg"), "photo"),
         (("mp4", "mkv", "webm", "mov", "avi"), "movie"), (("mp3", "flac", "wav", "ogg", "m4a", "opus"), "music"),
         (("pdf",), "pdf"), (("zip", "tar", "gz", "xz", "zst", "7z", "rar"), "zip"),
         (("xls", "xlsx", "ods", "csv"), "sheet"),
         (("py", "js", "ts", "lua", "sh", "fish", "rs", "go", "c", "h", "cpp", "json", "toml", "yaml", "yml",
           "css", "html", "conf", "ini", "rasi", "jsonc", "service"), "code"),
         (("md", "txt", "log", "rst"), "text")]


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
    __slots__ = ("kind", "title", "meta", "glyph", "gicon", "key", "data", "score", "state", "danger", "dot",
                 "pre", "tags")

    def __init__(self, kind, title, meta="", glyph="", gicon=None, key="", data=None, score=0.0, state=None,
                 danger=False):
        self.kind, self.title, self.meta, self.glyph, self.gicon = kind, title, meta, glyph, gicon
        self.key, self.data, self.score, self.state, self.danger = key, data, score, state, danger
        self.dot = None                                   # an SSH host: True reachable, False not
        self.pre = ""                                     # dim, before the title: a project's group ("work/")
        self.tags = []                                    # small (glyph, text, css class) after the title
