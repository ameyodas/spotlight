"""The shared look for the GTK 4 widgets: ~/.cache/theme/gtk4.css (colours like @glass and @fg,
sizes like var(--r-panel), the .card and menu styles), written by wal-theme.py from the wallpaper.

    from theme_css import Theme
    self.theme = Theme(CSS)      # the widget's own CSS goes on top of the shared one
    self.theme.load()            # on every show: picks up a new wallpaper's colours
"""
import os

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

PATH = os.path.expanduser("~/.cache/theme/gtk4.css")


def shared():
    try:
        with open(PATH) as f:
            return f.read()
    except OSError:      # not generated yet: wal-theme.py's defaults, roughly
        return ("@define-color fg #d8d4cc; @define-color bg #0a0d10; @define-color glass rgba(10,13,16,0.35);"
                "@define-color solid rgba(10,13,16,0.92); @define-color fill rgba(216,212,204,0.05);"
                "@define-color border rgba(216,212,204,0.2); @define-color line rgba(216,212,204,0.08);"
                "@define-color hover rgba(216,212,204,0.06); @define-color selected rgba(216,212,204,0.12);"
                "@define-color text2 rgba(216,212,204,0.6); @define-color text3 rgba(216,212,204,0.42);"
                "@define-color amber #f0aa50; @define-color red #ed5f6e;"
                "@define-color foreground #d8d4cc; @define-color background #0a0d10;"
                ":root { --r-panel: 18px; --r-card: 12px; --r-chip: 8px; --size-small: 11px; --size-body: 13px; }")


class Theme:
    def __init__(self, css, priority=Gtk.STYLE_PROVIDER_PRIORITY_USER + 1):
        self.css, self.stamp = css, None
        self.provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.provider, priority)
        self.load()

    def load(self):
        try:
            stamp = os.stat(PATH).st_mtime
        except OSError:
            stamp = 0
        if stamp != self.stamp:
            self.stamp = stamp
            self.provider.load_from_string(shared() + self.css)


def key_hints(*pairs):
    """The one footer format: key_hints("Enter", "open", "Esc", "close") -> "Enter open  ·  Esc close"."""
    return "  ·  ".join(f"{k} {a}" for k, a in zip(pairs[::2], pairs[1::2]))


def popover_menu(parent, entries, width=240, at=None):
    """The right-click menu every widget uses. entries: (glyph, label, callback[, key hint[, danger]]),
    or None for nothing (skipped). Picks run after the menu closes. at: (x, y) in parent to hang it from."""
    pop = Gtk.Popover(has_arrow=False, position=Gtk.PositionType.BOTTOM)
    pop.add_css_class("menu")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, width_request=width)
    pop.set_child(box)
    first = None
    for e in entries:
        if not e:
            continue
        glyph, label, cb = e[:3]
        hint = e[3] if len(e) > 3 else ""
        danger = len(e) > 4 and e[4]
        b = Gtk.Button()
        b.add_css_class("item")
        b.set_cursor(Gdk.Cursor.new_from_name("pointer"))
        row = Gtk.Box(spacing=10)
        icon = Gtk.Label(label=glyph)
        icon.add_css_class("item-icon")
        if danger:
            icon.add_css_class("danger")
        row.append(icon)
        row.append(Gtk.Label(label=label, xalign=0, hexpand=True))
        if hint:
            m = Gtk.Label(label=hint)
            m.add_css_class("item-meta")
            row.append(m)
        b.set_child(row)
        b.connect("clicked", lambda _b, cb=cb: (pop.popdown(), GLib.idle_add(lambda: (cb(), False)[1])))
        box.append(b)
        first = first or b
    pop.set_parent(parent)
    if at:
        r = Gdk.Rectangle()
        r.x, r.y, r.width, r.height = int(at[0]), int(at[1]), 1, 1
        pop.set_pointing_to(r)
    pop.connect("closed", lambda p: GLib.idle_add(lambda: (p.unparent(), False)[1]))
    pop.popup()
    if first:
        first.grab_focus()
    return pop


# ── cards: the layer surface every launcher-like tool is (Spotlight, characters, clipboard,
#    wallpapers, Ask Claude): the same pop-in, place, frame and click-outside-closes ──

def card_top():
    """Where keyboard-opened cards sit below the bar (the design values' "top")."""
    try:
        with open(os.path.expanduser("~/.cache/theme/rofi.rasi")) as f:
            for line in f:
                if line.strip().startswith("top:"):
                    return int(line.split(":")[1].strip().rstrip(";").rstrip("px"))
    except (OSError, ValueError):
        pass
    return 200


class LayerCard:
    """Make a Gtk window a card: an overlay layer that takes the keyboard, centred at the
    keyboard spot, its content in the shared .card frame (glass, outline, corners, sheen), and an
    invisible click-catcher under it so a click outside calls on_outside (closes it).

        card = LayerCard(win, "clipboard", app, (950, 560), on_outside=win.close)   # before it's shown
        card.wrap()            # after the window has its child: puts it in the card frame
        card.show() / card.hide()
    """

    def __init__(self, win, namespace, app, size, on_outside):
        gi.require_version("Gtk4LayerShell", "1.0")
        from gi.repository import Gtk4LayerShell as LS
        self.win, self.size = win, size
        win.add_css_class("layer-card")
        LS.init_for_window(win)
        LS.set_namespace(win, namespace)
        LS.set_layer(win, LS.Layer.OVERLAY)
        LS.set_keyboard_mode(win, LS.KeyboardMode.EXCLUSIVE)
        LS.set_anchor(win, LS.Edge.TOP, True)
        LS.set_margin(win, LS.Edge.TOP, self.top(size[1]))
        catch = Gtk.Window(application=app)
        catch.add_css_class("layer-card")
        LS.init_for_window(catch)
        LS.set_namespace(catch, namespace + "-backdrop")
        LS.set_layer(catch, LS.Layer.TOP)
        LS.set_keyboard_mode(catch, LS.KeyboardMode.NONE)
        LS.set_exclusive_zone(catch, -1)
        for edge in (LS.Edge.TOP, LS.Edge.BOTTOM, LS.Edge.LEFT, LS.Edge.RIGHT):
            LS.set_anchor(catch, edge, True)
        box = Gtk.Box(hexpand=True, vexpand=True)
        box.add_css_class("card-catcher")         # 1% tint: GTK doesn't draw a fully empty window
        catch.set_child(box)
        click = Gtk.GestureClick(button=0)
        click.connect("released", lambda *_: on_outside())
        catch.add_controller(click)
        self.catch = catch
        # the catcher never outlives the card: a leftover one would swallow every click on the screen
        win.connect("unmap", lambda *_: catch.set_visible(False))
        win.connect("destroy", lambda *_: catch.destroy())

    @staticmethod
    def top(height):
        """The keyboard spot (the design values' "top" below the bar), or higher for a card too
        tall to fit there (the keyboard window): then it's centred in the space under the bar."""
        top = card_top()
        try:
            mon = Gdk.Display.get_default().get_monitors().get_item(0).get_geometry()
            room = mon.height - 48                 # under the bar (28 px + its 10 px margin + a gap)
            if top + height + 16 > room:
                top = max(8, (room - height) // 2)
        except Exception:
            pass
        return top

    def wrap(self):
        """Put the window's content in the card frame, at the card's size. A layer surface is as
        big as its content asks (a window gets its size from the compositor): a big image preview
        would stretch the card off the screen. The content is fitted into the size instead."""
        child = self.win.get_child()
        self.win.set_child(None)
        w, h = self.size
        # the card's width is a minimum the content can't shrink below (short text in Ask Claude
        # made the card narrow); it can still grow if the content needs more (nothing gets clipped)
        cw, ch = child.get_size_request()
        child.set_size_request(max(cw, w - child.get_margin_start() - child.get_margin_end()), ch)
        # at least the card's size, at most what the content needs at minimum (never its natural
        # size, which for an image preview is the whole picture): nothing gets cut off
        # (width: at least the card's, set on the content above, because GTK ignores a minimum
        # content size when the policy is NEVER; height: exactly the card's)
        fit = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                 vscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                 min_content_width=w, min_content_height=h, max_content_height=h,
                                 propagate_natural_width=False, propagate_natural_height=False)
        fit.add_css_class("card-fit")
        fit.set_child(child)
        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        frame.add_css_class("card")
        frame.set_overflow(Gtk.Overflow.HIDDEN)   # inner backgrounds keep to the rounded corners
        frame.append(fit)
        self.win.set_child(frame)

    def show(self):
        self.catch.present()
        self.win.present()
        GLib.timeout_add(1500, self.check_shown)

    def check_shown(self):
        """If the card didn't come up, don't leave its invisible catcher over the screen."""
        if not self.win.get_mapped():
            self.catch.set_visible(False)
        return False

    def hide(self):
        self.win.set_visible(False)
        self.catch.set_visible(False)
