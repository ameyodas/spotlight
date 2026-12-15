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

The code: config.py (settings), app.py (the card), search.py, preview.py, remote.py (projects
and SSH), files.py (the files index), calc.py, common.py, style.py.
"""
import os
import socket
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from config import PREVIEW, SOCK, THEME_DIR, HERE  # noqa: E402   (no GTK: the client below has to be instant)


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

# Your desktop's shared widget look (theme_css.py, layer_shell.py) when it has one, so Spotlight
# matches the other cards; otherwise the copies here.
if os.path.isfile(os.path.join(THEME_DIR, "theme_css.py")):
    sys.path.insert(0, THEME_DIR)
    sys.path.remove(HERE)
    sys.path.insert(1, HERE)
import layer_shell  # noqa: E402   gtk4-layer-shell: preloaded before GTK (layer_shell.py)
if PREVIEW is None:
    layer_shell.preload()

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")

layer_shell.forget()   # programs started from here don't get gtk4-layer-shell preloaded

from app import Spotlight  # noqa: E402

if __name__ == "__main__":
    Spotlight().run([])
