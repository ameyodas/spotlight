#!/usr/bin/env bash
# Install Spotlight for this user, straight from this checkout (no sudo, nothing copied):
#   ~/.local/bin/spotlight                       -> spotlight/spotlight.py
#   ~/.config/systemd/user/spotlight.service     -> systemd/spotlight.service
# so a `git pull` here is all an update needs (then: systemctl --user restart spotlight).
#
#   ./install.sh             link everything, reload systemd (restarts a running Spotlight)
#   ./install.sh --enable    ...and start it now and with every graphical session
#   ./install.sh --uninstall stop it and remove the links (pins and history stay)
#
# Then bind a key to it and add its layer rules: see the README (Then, in Hyprland).
set -euo pipefail

HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
BIN="$HOME/.local/bin"
UNITS="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNIT="$UNITS/spotlight.service"
WANTS="$UNITS/graphical-session.target.wants/spotlight.service"

say() { printf '  %s\n' "$*"; }

# link SRC DST: replace DST with a symlink to SRC; anything else already there is kept as DST.bak
link() {
    local src="$1" dst="$2"
    [ "$(readlink -f "$dst" 2>/dev/null)" = "$(readlink -f "$src")" ] && { say "already linked  ${dst/#$HOME/\~}"; return; }
    if [ -e "$dst" ] && [ ! -L "$dst" ]; then mv "$dst" "$dst.bak"; say "kept the old ${dst/#$HOME/\~} as .bak"; fi
    mkdir -p "$(dirname "$dst")"
    ln -sfn "$src" "$dst"
    say "linked  ${dst/#$HOME/\~} -> ${src/#$HOME/\~}"
}

check_deps() {
    local missing=()
    /usr/bin/python3 -c 'import gi; gi.require_version("Gtk", "4.0"); from gi.repository import Gtk' 2>/dev/null \
        || missing+=(python-gobject gtk4)
    [ -e /usr/lib/libgtk4-layer-shell.so ] || missing+=(gtk4-layer-shell)
    command -v hyprctl >/dev/null || missing+=(hyprland)
    command -v fd >/dev/null || missing+=(fd)
    if [ ${#missing[@]} -gt 0 ]; then
        say "Missing packages. Install them, then run this again:"
        say "  sudo pacman -S --needed ${missing[*]}"
        exit 1
    fi
    fc-list 2>/dev/null | grep -qi tabler || say "the icons need the Tabler font: yay -S ttf-tabler-icons"
    local opt
    for opt in qalc:calculator kitty:"! shell commands" wl-copy:copying \
               pdftoppm:"PDF previews" ffmpeg:"video previews" magick:"image previews" git:projects ssh:"SSH mode"; do
        command -v "${opt%%:*}" >/dev/null || say "optional: ${opt%%:*} isn't installed (${opt#*:})"
    done
}

case "${1:-}" in
    --uninstall)
        systemctl --user disable --now spotlight.service 2>/dev/null || true
        for f in "$BIN/spotlight" "$UNIT" "$WANTS"; do
            [ -L "$f" ] && rm "$f" && say "removed ${f/#$HOME/\~}"
        done
        systemctl --user daemon-reload
        say "Uninstalled. Pins and recent picks (~/.local/state/spotlight.json) are still there."
        exit 0 ;;
    ""|--enable) ;;
    *) sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac

check_deps
link "$HERE/spotlight/spotlight.py" "$BIN/spotlight"
link "$HERE/systemd/spotlight.service" "$UNIT"
# Enabled before from another copy of the unit: point its autostart link at this one by hand.
# (Not `systemctl reenable`: disabling a linked unit deletes the link to it in $UNITS too.)
if [ -L "$WANTS" ] && [ "$(readlink -f "$WANTS")" != "$(readlink -f "$HERE/systemd/spotlight.service")" ]; then
    ln -sfn "$UNIT" "$WANTS" && say "re-pointed its autostart link"
fi
systemctl --user daemon-reload
if [ "${1:-}" = --enable ]; then
    systemctl --user enable --now spotlight.service && say "enabled and started"
elif systemctl --user is-active -q spotlight.service; then
    systemctl --user restart spotlight.service && say "restarted the running Spotlight"
fi
case ":$PATH:" in *":$BIN:"*) ;; *) say "note: $BIN isn't on your PATH; call it as $BIN/spotlight";; esac
say "Done. Try: spotlight"
