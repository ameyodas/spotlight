"""gtk4-layer-shell for the widgets that are layers (Spotlight, characters, clipboard,
wallpapers, Ask Claude, shelf, system widget, island, hot corners). Import this first, before gi:

    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import layer_shell
    layer_shell.preload()          # re-execs once with the library preloaded
    ... import gi, Gtk, Gtk4LayerShell ...
    layer_shell.forget()           # programs started from here don't get it

The library has to be loaded before libwayland-client, hence the re-exec with LD_PRELOAD. Once it's
loaded, LD_PRELOAD goes back to what it was: otherwise every program the widget starts (wl-copy,
hyprctl, git, apps) would load it, and GTK with it (~0.1 s each).
"""
import os
import sys

LIB = "/usr/lib/libgtk4-layer-shell.so"


def preload():
    if "libgtk4-layer-shell" not in os.environ.get("LD_PRELOAD", "") and os.path.exists(LIB):
        os.environ["LD_PRELOAD"] = (LIB + " " + os.environ.get("LD_PRELOAD", "")).strip()
        os.execv(sys.executable, [sys.executable] + sys.argv)
    # GTK 4.24 + Hyprland: an empty background-effect would switch off the layer blur
    os.environ.setdefault("GDK_WAYLAND_DISABLE", "ext_background_effect_manager_v1")


def forget():
    os.environ["LD_PRELOAD"] = " ".join(p for p in os.environ.get("LD_PRELOAD", "").split() if p != LIB)
    if not os.environ["LD_PRELOAD"]:
        del os.environ["LD_PRELOAD"]
