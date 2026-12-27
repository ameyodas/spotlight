"""Spotlight's settings: the defaults here, then ~/.config/spotlight/config.toml (every key is
optional; config.example.toml lists them), then the SPOTLIGHT_* environment variables. No GTK in
this file: the `spotlight` command reads it before anything else."""
import os
import shutil
import sys
import tomllib

HOME = os.path.expanduser("~")
HERE = os.path.dirname(os.path.realpath(__file__))
RUNTIME = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
# SPOTLIGHT_PREVIEW=text: a plain window with that typed (for checking the design under
# GDK_BACKEND=broadway); no layer shell, no keyboard grab, and its own socket for "type TEXT" etc.
PREVIEW = os.environ.get("SPOTLIGHT_PREVIEW")
SOCK = os.path.join(RUNTIME, "spotlight.sock" if PREVIEW is None else "spotlight-preview.sock")
CONFIG_FILE = os.path.join(os.environ.get("XDG_CONFIG_HOME", f"{HOME}/.config"), "spotlight", "config.toml")


def _load():
    try:
        with open(CONFIG_FILE, "rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, tomllib.TOMLDecodeError) as e:
        print(f"spotlight: ignoring {CONFIG_FILE}: {e}", file=sys.stderr)
        return {}


_conf = _load()


def _opt(table, key, default):
    """table[key] if it's the same type as the default, else the default (and a note)."""
    v = table.get(key, default) if isinstance(table, dict) else default
    if isinstance(default, int) and not isinstance(default, bool) and isinstance(v, int) and not isinstance(v, bool):
        return v
    if type(v) is not type(default) and default is not None:
        kind = {int: "a number", str: "text", bool: "true or false", list: "a list"}.get(type(default), "something else")
        print(f"spotlight: {key} should be {kind}; using {default!r}", file=sys.stderr)
        return default
    return v


def _path(p):
    return os.path.expanduser(p) if p else p


def _first_installed(names, fallback):
    return next((n for n in names if shutil.which(n)), fallback)


_files, _projects = _conf.get("files", {}), _conf.get("projects", {})

# the card
WIDTH = max(600, _opt(_conf, "width", 860))
BODY_H = max(300, _opt(_conf, "height", 460))
PANE_W = 330
IDLE_CLOSE = _opt(_conf, "close_after", 60)    # open with no input for this long -> close (never keep the keyboard)

# apps it hands things to
EDITOR = _opt(_conf, "editor", "") or _first_installed(
    ["code", "codium", "zed", "windsurf", "cursor", "subl"], "xdg-open")   # projects open in it
FILE_MANAGER = _opt(_conf, "file_manager", "") or _first_installed(
    ["dolphin", "nautilus", "thunar", "nemo"], "xdg-open")
_NAMES = {"code": "VS Code", "codium": "VSCodium", "zed": "Zed", "windsurf": "Windsurf", "cursor": "Cursor",
          "subl": "Sublime Text", "xdg-open": "the default app", "dolphin": "Dolphin", "nautilus": "Files",
          "thunar": "Thunar", "nemo": "Nemo"}
EDITOR_NAME = _NAMES.get(os.path.basename(EDITOR), os.path.basename(EDITOR).capitalize())
# VS Code and its forks open SSH hosts themselves (ssh-remote+host)
REMOTE_EDITOR = os.path.basename(EDITOR) in ("code", "code-oss", "codium", "vscodium", "windsurf", "cursor")
FILE_MANAGER_NAME = _NAMES.get(os.path.basename(FILE_MANAGER), os.path.basename(FILE_MANAGER).capitalize())

# the files search: these folders in your home, this many levels deep
FILE_DIRS = [d for d in _opt(_files, "dirs", ["Desktop", "Documents", "Downloads", "Pictures", "Videos",
                                                 "Music", "dev"]) if isinstance(d, str)]
FILE_DEPTH = max(1, _opt(_files, "depth", 4))
FILE_WATCH = _opt(_files, "watch", True)        # re-index as soon as something changes there
PROJECTS_SHOWN = _path(_opt(_projects, "root", "~/dev")).rstrip("/")   # as you'd write it (~/dev, not its link target)
PROJECTS_ROOT = os.path.realpath(PROJECTS_SHOWN)

# where your desktop's own pieces are (see the README); the environment variables win. The
# defaults are Steppe's folder (~/.local/share/steppe; desk is its old name), else where they were before it.
STEPPE = next((d for d in map(os.path.expanduser, ("~/.local/share/steppe", "~/.local/share/desk")) if os.path.isdir(d)),
              os.path.expanduser("~/.local/share/steppe"))


def _found(new, old):
    return new if os.path.exists(os.path.expanduser(new)) or not os.path.exists(os.path.expanduser(old)) else old


THEME_DIR = os.environ.get("SPOTLIGHT_THEME_DIR") or _path(_opt(_conf, "theme_dir", _found(f"{STEPPE}/lib", "~/.config/hypr/scripts")))
ACTIONS = os.environ.get("SPOTLIGHT_ACTIONS") or _path(_opt(_conf, "actions", _found(f"{STEPPE}/menus/palette.py", "~/.config/rofi/scripts/palette.py")))
ASK_CLAUDE = _path(_opt(_conf, "ask_claude", _found(f"{STEPPE}/apps/ask-claude.py", "~/.config/hypr/scripts/ask-claude.py")))
HAS_ASK = os.access(ASK_CLAUDE, os.X_OK)              # no Ask Claude: no "?" and no Shift+Enter

STATE = f"{HOME}/.local/state/spotlight.json"            # pinned apps, recent picks and how often
CACHE = f"{HOME}/.cache/spotlight"
FILES = f"{CACHE}/files.txt"                             # the files index, one path per line
ASKPASS = os.path.join(HERE, "ssh-askpass.sh")           # hands a typed password to ssh once
ASK_FILE = os.path.join(RUNTIME, "ask-claude.question")

# modes: typing the prefix turns into a chip in the search box (Backspace on an empty box leaves it)
CHIPS = {"forward": "Forward a port", "password": "Password", "calc": "Calc", "actions": "Actions", "shell": "Shell", "ask": "Ask Claude", "files": "Files",
         "web": "Web", "projects": "Projects", "ssh": "SSH",
         "settings": "Settings", "cat": "Cat"}                       # and "site:yt" etc. (SITES)
PLACEHOLDER = {"calc": "12*7, 5 ft in cm, 20 usd in inr…", "actions": "Search actions…", "shell": "A command…",
               "ask": "Ask Claude anything…", "files": "A folder in your home (or / for the root)…", "web": "Search the web…", "projects": "Search projects…",
               "ssh": "Search hosts, or user@host to connect…", "settings": "Search settings…", "cat": "Tell the cat…",
               "forward": "8080, or local:remote like 3000:8080", "password": "The password (empty: your key)"}
DDG = "https://api.duckduckgo.com/?format=json&no_html=1&skip_disambig=1&t=spotlight&q="
DDG_SUGGEST = "https://duckduckgo.com/ac/?type=list&q="
DDG_SEARCH = "https://duckduckgo.com/?q="
WIKI_FIND = "https://en.wikipedia.org/w/api.php?action=opensearch&limit=1&namespace=0&format=json&search="
WIKI_SUMMARY = "https://en.wikipedia.org/api/rest_v1/page/summary/"
UA = {"User-Agent": "spotlight/1.0 (a desktop launcher)"}

# "@yt cats": search a site straight away. [sites] in the config adds more or changes these
# (yt = { name = "YouTube", url = "https://…{}", icon = 0xec90 }); yt = false drops one.
SITES = {"yt": ("YouTube", 0xec90, "https://www.youtube.com/results?search_query={}"),
         "gh": ("GitHub", 0xec1c, "https://github.com/search?type=repositories&q={}"),
         "w": ("Wikipedia", 0xfa79, "https://en.wikipedia.org/w/index.php?search={}"),
         "maps": ("Maps", 0xeae9, "https://www.google.com/maps/search/{}"),
         "r": ("Reddit", 0xec8e, "https://www.reddit.com/search/?q={}"),
         "aw": ("Arch Wiki", 0xeb54, "https://wiki.archlinux.org/index.php?search={}"),
         "aur": ("AUR", 0xeaff, "https://aur.archlinux.org/packages?K={}")}
for _key, _s in (_conf.get("sites") or {}).items():
    if _s is False:
        SITES.pop(_key, None)
    elif isinstance(_s, dict) and isinstance(_s.get("url"), str) and "{}" in _s["url"]:
        _old = SITES.get(_key, (_key, 0xeb1c, ""))
        SITES[_key] = (str(_s.get("name", _old[0])), int(_s.get("icon", _old[1])), _s["url"])
    else:
        print(f"spotlight: sites.{_key} needs a url with {{}} where the search goes", file=sys.stderr)
