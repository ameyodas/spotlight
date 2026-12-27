#!/bin/bash
# SSH_ASKPASS helper for Spotlight's SSH mode (port forwards). ssh runs it with its prompt as $1 and
# reads the answer.
#  - The password typed in Spotlight is handed over once: it sits in a 0600 file in $XDG_RUNTIME_DIR
#    (path in $SSH_MENU_PW) and is deleted as soon as it's read. Nothing is ever stored.
#  - Any further prompt (wrong password, key passphrase, unknown host key) pops up a rofi box instead:
#    Steppe's styled menus (lib/menu-lib.sh, or $SPOTLIGHT_MENU_LIB), else plain rofi.
LIB="${SPOTLIGHT_MENU_LIB:-$HOME/.local/share/steppe/lib/menu-lib.sh}"
[ -r "$LIB" ] || LIB="$HOME/.local/share/desk/lib/menu-lib.sh"      # its name until v3.17
[ -r "$LIB" ] || LIB="$HOME/.config/rofi/scripts/menu-lib.sh"      # and where it was before that
if [ -f "$LIB" ]; then
    source "$LIB"
else
    esc() { cat; }
    row() { printf '%s  %s\n' "$2" "${3:-}"; }
    menu() { rofi -dmenu -i -format i -no-custom -mesg "$1"; }
    ask() { rofi -dmenu -password -lines 0 -mesg "$1" -p ""; }
fi
prompt="$1"
lower="${prompt,,}"

if [[ $lower == *password* && -n $SSH_MENU_PW && -f $SSH_MENU_PW ]]; then
    cat "$SSH_MENU_PW"; rm -f "$SSH_MENU_PW"
    exit 0
fi

mesg=$(printf '%s' "$prompt" | esc)

# first connection to a host: show the fingerprint, ask whether to trust it
if [[ $lower == *"(yes/no"* ]]; then
    host=$(printf '%s' "$prompt" | grep -oP "authenticity of host '\K[^']+" | head -1)
    fp=$(printf '%s' "$prompt" | grep -oE '(ED25519|ECDSA|RSA|DSA) key fingerprint is:? SHA256:[A-Za-z0-9+/]+' | sed -E 's/ key fingerprint is:? / · /' | head -1)
    i=$(printf '%s\n' "$(row $'\U0000eb22' 'Trust and connect' "${fp:-new host key}" '#6ec882')" \
                      "$(row $'\U0000eb55' 'Cancel')" \
        | menu "New host ${host:-key} · first time connecting, check the fingerprint" search 2)
    [ "$i" = 0 ] && echo yes || echo no
    exit 0
fi

ask "$mesg" "Type and press Enter" -password || exit 1
