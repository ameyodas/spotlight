# spotlight

One search box for Hyprland: apps, files, actions, a calculator, a shell, SSH hosts, your git
projects and a quick web answer, in a GTK 4 card that drops in over your windows.

It stays resident, so it opens instantly. A keybind runs `spotlight`, which only tells the running
one to show itself.

## What it does

- **Nothing typed.** Your pinned apps as a row of icons (Ctrl+1–9), your recent picks, then all
  apps A to Z.
- **One list, ranked together.** What you pick often and lately rises. Typos and initials match:
  "vsc" finds Visual Studio Code. An app that's already open says "Switch to"; Ctrl+Enter opens a
  new window instead.
- **Prefixes.** Each turns into a chip in the search box:

  | Type | Mode |
  |---|---|
  | `=` | calculator: `12*7`, `5 ft to cm`, `20 usd to inr`, `x+2=5` (qalc); Enter copies |
  | `>` | actions: the command palette, if your dotfiles have one (see below) |
  | `!` | run a shell command in a floating terminal |
  | `~` or `/` | browse folders; Tab completes |
  | `?` | ask Claude (hands the question to an Ask Claude card) |
  | `@yt`, `@gh`, `@w`, `@maps`, `@r`, `@aw`, `@aur` | search that site |
  | `@ ` | web only: DuckDuckGo's answer and suggestions |
  | `#` | your git projects under `~/dev` (Enter opens the editor, Ctrl+Enter a terminal) |
  | `ssh ` | your SSH hosts with a reachable dot; connect, open files, forward a port, or type `user@host` |

- **Preview pane.** Images, a video frame, a PDF's first page, text and code, a folder's contents.
  Shift+Space makes it big.
- **Web.** The last row searches DuckDuckGo. Rest on it and you get DuckDuckGo's instant answer or
  Wikipedia's summary, with a picture. Nothing is sent while you only type. Shift+Enter hands the
  search to Ask Claude.
- **Keys.** Enter opens. Ctrl+Enter is the alternative. Tab or right-click shows what else you can
  do with a row. Esc clears the text, then the mode, then closes.

## Requirements

Arch Linux and Hyprland, with:

```bash
sudo pacman -S --needed python-gobject gtk4 gtk4-layer-shell
```

Optional, each for one feature: `libqalculate` (calculator), `fd` (file search), `kitty` (`!`
commands), `wl-clipboard` (copying), `poppler` (PDF previews), `ffmpeg` (video previews),
`imagemagick` (image previews), `git` (projects), `openssh` (SSH mode), `rofi` (extra SSH prompts).

## Install

```bash
git clone https://github.com/ameyodas/spotlight.git ~/dev/personal/spotlight
~/dev/personal/spotlight/install.sh --enable
```

`install.sh` links `~/.local/bin/spotlight` and `~/.config/systemd/user/spotlight.service` back
into the checkout, so `git pull` is all an update needs. `--uninstall` removes the links.

Bind a key to it, for example in `hyprland.conf`:

```ini
bind = SUPER, SPACE, exec, ~/.local/bin/spotlight
```

`spotlight` toggles it, `spotlight --open TEXT` opens it with TEXT typed, `spotlight --mode projects`
(or `ssh`) opens a mode, and `--close` closes it. If the service isn't running, it is started first.

## With the dotfiles

It works on its own, and picks these up from [ameyodas/dotfiles](https://github.com/ameyodas/dotfiles)
when they're there:

| What | Where it looks | Without it |
|---|---|---|
| The shared card look (wallpaper colours, sizes) | `~/.config/hypr/scripts/theme_css.py` (or `$SPOTLIGHT_THEME_DIR`) | the copy in `spotlight/` |
| Actions (`>`, Settings…, the cat's list) | `~/.config/rofi/scripts/palette.py` (or `$SPOTLIGHT_ACTIONS`) | no actions |
| Ask Claude | `ask-claude.service`, else `~/.config/hypr/scripts/ask-claude.py` | no Ask Claude |
| Styled SSH prompts | `~/.config/rofi/scripts/menu-lib.sh` (or `$SPOTLIGHT_MENU_LIB`) | plain rofi |

The dotfiles' `setup.sh` clones this repo and runs `install.sh`.

## Files

- `spotlight/spotlight.py`: the card and the `spotlight` command
- `spotlight/apps_lib.py`: apps from their `.desktop` files, and launch counts
- `spotlight/projects_lib.py`: git projects under `~/dev`
- `spotlight/ssh_hosts.py`: hosts from `~/.ssh/config` and your history, reachability, port forwards
- `spotlight/ssh-askpass.sh`: hands a password typed in Spotlight to ssh once, never stored
- `spotlight/theme_css.py`, `spotlight/layer_shell.py`: the card look and gtk4-layer-shell loading

It keeps pinned apps and recent picks in `~/.local/state/spotlight.json`, app launch counts in
`~/.cache/rofi3.druncache` (rofi's format), and its file index in `~/.cache/spotlight/`.
