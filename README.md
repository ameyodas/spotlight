# spotlight

![Spotlight showing Wikipedia's answer for "pallas cat"](docs/web.png)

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
  | `>` | actions: the command palette, if your desktop has one (see below) |
  | `!` | run a shell command in a floating terminal |
  | `~` or `/` | browse folders; Tab completes |
  | `?` | ask Claude (hands the question to an Ask Claude card, if you have one) |
  | `@yt`, `@gh`, `@w`, `@maps`, `@r`, `@aw`, `@aur` | search that site (add your own in the config) |
  | `@ ` | web only: DuckDuckGo's answer and suggestions |
  | `#` | your git projects under `~/dev`, each with an icon for what it's built with (Python, React, Rust…), its branch, commits to push or pull and changed files; type a name, a folder or a stack ("react") — Enter opens the editor, Ctrl+Enter a terminal |
  | `ssh ` | your SSH hosts with a reachable dot and tags for an open session, an unusual port or a jump host; Enter connects (or switches to the window already logged in there), Ctrl+Enter opens its files; Tab: open it in your editor over SSH, forward a port, save a host from your history to `~/.ssh/config` or forget it; or type `user@host` |

- **Preview pane.** Images, a video frame, a PDF's first page, text and code, a folder's contents.
  Shift+Space makes it big.
- **Files.** Your usual folders a few levels deep. New, removed and renamed files show up within
  a couple of seconds.
- **Web.** The last row searches DuckDuckGo. Rest on it and you get DuckDuckGo's instant answer or
  Wikipedia's summary, with a picture. Nothing is sent while you only type.
- **Keys.** Enter opens. Ctrl+Enter is the alternative. Tab or right-click shows what else you can
  do with a row. Esc clears the text, then the mode, then closes.

| | |
|---|---|
| ![The calculator converting 20 USD to INR](docs/calc.png) | ![Searching for Blender](docs/apps.png) |
| ![Browsing a folder with an image preview](docs/files.png) | |

## Install

### From the AUR

```bash
yay -S hypr-spotlight-git
systemctl --user enable --now spotlight
```

(The package is `hypr-spotlight-git` because the AUR's `spotlight` is an unrelated wallpaper tool.)

### From a checkout

Needs `python-gobject`, `gtk4`, `gtk4-layer-shell`, `fd` and the `ttf-tabler-icons` font (AUR):

```bash
git clone https://github.com/ameyodas/spotlight.git ~/dev/personal/spotlight
~/dev/personal/spotlight/install.sh --enable
```

`install.sh` links `~/.local/bin/spotlight` and `~/.config/systemd/user/spotlight.service` back
into the checkout, so `git pull` is all an update needs. `--uninstall` removes the links.

Optional, each for one feature: `libqalculate` (calculator), `kitty` (`!` commands, terminals),
`wl-clipboard` (copying), `poppler` (PDF previews), `ffmpeg` (video previews), `imagemagick`
(image previews), `git` (projects), `openssh` (SSH mode), `rofi` (extra SSH prompts). The card's
font is SF Pro Text if you have it (`apple-fonts`), else Inter or Cantarell.

### Then, in Hyprland

Bind a key, and give the card its blur and animation (Hyprland's Lua config):

```lua
hl.bind("SUPER + SPACE", hl.dsp.exec_cmd("spotlight"))
hl.layer_rule({ match = { namespace = "^spotlight$" }, blur = true, ignore_alpha = 0, animation = "slide bottom" })
hl.layer_rule({ match = { namespace = "^spotlight-backdrop$" }, no_anim = true })   -- the click-outside catcher
hl.window_rule({ match = { class = "^spotlight-shell$" }, float = true, center = true, size = "1000 600" })   -- "!" commands
```

With a `hyprland.conf`: `bind = SUPER, SPACE, exec, spotlight`, `layerrule = blur, spotlight` and
`layerrule = ignorealpha 0, spotlight`.

`spotlight` toggles it, `spotlight --open TEXT` opens it with TEXT typed, `spotlight --mode projects`
(or `ssh`) opens a mode, and `--close` closes it. If the service isn't running, it is started first.

## Settings

`~/.config/spotlight/config.toml`. Every key is optional; [config.example.toml](config.example.toml)
lists them with their defaults:

```toml
editor = "zed"                 # projects open in it (default: the first of code, codium, zed, windsurf, cursor, subl)
file_manager = "nautilus"      # default: the first of dolphin, nautilus, thunar, nemo
width = 900                    # the card
height = 480
close_after = 60               # seconds with no input

[files]
dirs = ["Documents", "Downloads", "Pictures", "dev"]
depth = 4
watch = true                   # re-index on changes (else every 10 minutes)

[projects]
root = "~/code"

[sites]
npm = { name = "npm", url = "https://www.npmjs.com/search?q={}" }
aur = false                    # drop one
```

Restart it after a change: `systemctl --user restart spotlight`.

## With Steppe

It works on its own, and picks these up from [Steppe](https://github.com/ameyodas/steppe), the desktop it was made for,
when they're there:

| What | Where it looks | Without it |
|---|---|---|
| The shared card look (wallpaper colours, sizes) | `~/.cache/theme/gtk4.css`, and `theme_css.py` in `theme_dir` (`~/.local/share/steppe/lib`) | `default-theme.css` here |
| Actions (`>`, Settings…, the cat's list) | `actions` = `~/.local/share/steppe/menus/palette.py` | no `>` mode |
| Ask Claude (`?`, Shift+Enter on the web row) | `ask-claude.service`, `ask_claude` = `~/.local/share/steppe/apps/ask-claude.py` | no `?` mode |
| Styled SSH prompts | `~/.local/share/steppe/lib/menu-lib.sh` (or `$SPOTLIGHT_MENU_LIB`) | plain rofi |

Steppe's `setup.sh` clones this repo and runs `install.sh`.

## Code

All in `spotlight/`:

| File | What |
|---|---|
| `spotlight.py` | the `spotlight` command (a tiny socket client) and the service's start |
| `config.py` | the settings: defaults, then the config file, then `SPOTLIGHT_*` variables |
| `app.py` | the card: window, keys, rows, what Enter does, options |
| `search.py` | what's typed → rows: apps, files, actions, windows, modes, ranking |
| `preview.py` | the pane on the right, and the web answer |
| `remote.py` | projects mode and SSH mode |
| `files.py` | the files index and the folder watcher |
| `calc.py` | one resident qalc |
| `apps_lib.py`, `projects_lib.py`, `ssh_hosts.py` | apps and launch counts, git repos, SSH hosts and forwards |
| `common.py`, `style.py`, `actions.py` | helpers, the card's CSS, the command palette hook |
| `theme_css.py`, `layer_shell.py`, `default-theme.css` | the card look and gtk4-layer-shell loading |
| `ssh-askpass.sh` | hands a password typed in Spotlight to ssh once, never stored |

It keeps pinned apps and recent picks in `~/.local/state/spotlight.json`, app launch counts in
`~/.cache/rofi3.druncache` (rofi's format), and its file index in `~/.cache/spotlight/`.

To check a design change without opening it on your screen, render it with GTK's Broadway backend:

```bash
gtk4-broadwayd :5 &
GDK_BACKEND=broadway BROADWAY_DISPLAY=:5 SPOTLIGHT_PREVIEW="=2+2" python3 spotlight/spotlight.py
```

then open http://127.0.0.1:8085 (in preview mode it also takes `type TEXT` / `key NAME` on
`$XDG_RUNTIME_DIR/spotlight-preview.sock`).

## Licence

MIT
