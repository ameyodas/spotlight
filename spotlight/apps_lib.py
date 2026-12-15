"""Apps from their .desktop files, launched the way a keybind would, with the launch counts that
rank them: Spotlight's (Super+Space, spotlight.py)."""
import os
import re
import shlex
import subprocess

import gi
gi.require_version("Gio", "2.0")
gi.require_version("GioUnix", "2.0")
from gi.repository import Gio, GioUnix, GLib  # noqa: E402

HOME = os.path.expanduser("~")
HISTORY = f"{HOME}/.cache/rofi3.druncache"          # launch counts: "count desktop-id" per line (rofi's format)


def read_history():
    """{desktop id: launches}."""
    hist = {}
    try:
        with open(HISTORY) as f:
            for line in f:
                n, _, app_id = line.strip().partition(" ")
                if n.isdigit() and app_id:
                    hist[app_id] = int(n)
    except OSError:
        pass
    return hist


def count_launch(app_id):
    hist = read_history()
    hist[app_id] = hist.get(app_id, 0) + 1
    try:
        tmp = HISTORY + ".start"
        with open(tmp, "w") as f:
            f.writelines(f"{n} {k}\n" for k, n in sorted(hist.items(), key=lambda kv: -kv[1]))
        os.replace(tmp, HISTORY)
    except OSError:
        pass


class App:
    def __init__(self, info):
        self.info = info
        self.id = info.get_id()
        self.name = info.get_display_name() or info.get_name() or self.id
        self.path = info.get_filename() or ""
        self.categories = [c for c in (info.get_categories() or "").split(";") if c]


def load_apps():
    apps = {}
    for info in Gio.AppInfo.get_all():
        if not isinstance(info, GioUnix.DesktopAppInfo) or not info.should_show():
            continue
        a = App(info)
        apps.setdefault(a.id, a)
    return sorted(apps.values(), key=lambda a: a.name.lower())


def exec_argv(app, action=None):
    """The command of an app (or one of its desktop actions), field codes dropped."""
    kf = GLib.KeyFile()
    kf.load_from_file(app.path, GLib.KeyFileFlags.NONE)
    group = "Desktop Entry" if action is None else f"Desktop Action {action}"
    try:
        argv = GLib.shell_parse_argv(kf.get_string(group, "Exec"))[1]
    except GLib.Error:
        return None
    out = []
    for a in argv:
        if re.fullmatch(r"%[fFuUdDnNvmk]", a):
            continue
        if a == "%i":
            continue
        out.append(a.replace("%c", app.name).replace("%k", app.path).replace("%%", "%"))
    try:
        if kf.get_boolean("Desktop Entry", "Terminal"):
            out = ["kitty", "-e", *out]
    except GLib.Error:
        pass
    try:
        workdir = kf.get_string("Desktop Entry", "Path")
    except GLib.Error:
        workdir = ""
    return out, workdir


def hypr_exec(argv, workdir="", workspace=None):
    """Start it from Hyprland, like a keybind does: a clean environment, not a child of this
    service, and Hyprland's own rules (e.g. which workspace) apply."""
    cmd = shlex.join(argv)
    if workdir:
        cmd = f"cd {shlex.quote(workdir)} && {cmd}"
    rules = f', {{ workspace = "{workspace}" }}' if workspace else ""
    lua = f"hl.dsp.exec_cmd([==[{cmd}]==]{rules})"
    subprocess.Popen(["hyprctl", "dispatch", lua], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
