"""Projects mode (#: your git repos) and SSH mode (ssh: hosts, connections, port forwards)."""
import os
import re
import subprocess
import tempfile
import threading
import time

from gi.repository import GLib

import ssh_hosts
from apps_lib import hypr_exec
from projects_lib import ago, scan as scan_projects
from config import ASKPASS, EDITOR, FILE_MANAGER, HOME
from common import G, R, copy, match, notify

TERMINALS = re.compile(r"kitty|wezterm|ghostty|alacritty|foot|konsole|terminal|termite|urxvt|xterm")


class RemoteMixin:

    def refresh_projects(self):
        if time.time() - self.projects_at < 60:
            return
        self.projects_at = time.time()

        def work():
            res = scan_projects()
            GLib.idle_add(self.got_projects, res)
        threading.Thread(target=work, daemon=True).start()

    def got_projects(self, res):
        self.projects = res
        if self.win.get_visible() and (self.chip == "projects" or self.entry.get_text().strip()):
            self.search()
        return False

    def refresh_hosts(self):
        self.hosts, self.host_on, self.ssh_live = ssh_hosts.hosts(), ssh_hosts.status(), ssh_hosts.sessions()
        if time.time() - self.hosts_at < 60:
            return
        self.hosts_at = time.time()

        def work(hs):
            res = ssh_hosts.probe_all(hs)
            GLib.idle_add(self.got_hosts, res)
        threading.Thread(target=work, args=(list(self.hosts),), daemon=True).start()

    def got_hosts(self, res):
        self.host_on.update(res)
        if self.win.get_visible() and self.chip == "ssh":
            sel = self.selected()
            self.search()
            for row in self.results:                      # stay on the same host
                if sel and row.r.key == sel.key:
                    self.list.select_row(row)
        return False

    def project_row(self, p, score=0.0):
        r = R("project", p.name, ago(p.when) if p.when else "", G.get(p.icon, G["repo"]), key="project:" + p.path,
              data=p, score=score)
        r.pre = p.group + "/" if p.group else ""
        r.tags = [t for t in (
            (G["branch"], p.side_branch, "") if p.side_branch else None,
            (G["ahead"], str(p.ahead), "push") if p.ahead else None,        # commits not pushed yet
            (G["behind"], str(p.behind), "") if p.behind else None,         # commits to pull
            (G["diff"], str(p.changed), "changed") if p.changed else None) if t]
        return r

    def project_rows(self, q):
        """# mode: every project, or those whose name, folder or stack ("react", "rust") matches."""
        def score(p):
            return max(match(q, p.name), 0.8 * match(q, p.group), *(0.7 * match(q, s) for s in p.stack))
        rows = [self.project_row(p, score(p) if q else 0) for p in self.projects]
        if q:
            rows = sorted((r for r in rows if r.score), key=lambda r: -r.score)
        return rows or ["Looking for git repos under ~/dev…" if not self.projects else "No project matches"]

    def host_row(self, h, score=0.0):
        """A saved host by its name; one from the history as user@ (dim) and its short name; tags for
        an open session, a port other than 22, a jump host and the port forwards running to it."""
        user, _, host = h["dest"].rpartition("@")
        new = h["detail"] == "a new connection"
        meta = "new" if new else ago(h["when"]) + " ago" if h["when"] else ""
        r = R("host", h["label"] if h["saved"] else ssh_hosts.short(host), meta, G["host"], key="host:" + h["key"],
              data=h, score=score)
        r.pre = "" if h["saved"] or not user else user + "@"
        fwds = sum(1 for _, _, dest in ssh_hosts.forwards() if dest == h["dest"])
        r.tags = [t for t in (
            (G["live"], "open", "live") if self.ssh_live.get(h["key"]) else None,
            ("", ":" + h["port"], "") if h["port"] not in ("", "22") and not h["saved"] else None,
            (G["jump"], "jump", "") if h["key"] in self.host_on and self.host_on[h["key"]] is None else None,
            (G["fwd"], str(fwds), "") if fwds else None) if t]
        r.dot = self.host_on.get(h["key"])
        return r

    def ssh_rows(self, q):
        rows = []
        for pid, spec, dest in ssh_hosts.forwards():
            lport, _, rport = spec.split(":")[0], None, spec.split(":")[-1]
            if not q or match(q, dest):
                rows.append(R("forward", f"localhost:{lport} → {dest}:{rport}", "running · Enter stops it",
                              G["fwd"], data=(pid, spec, dest)))
        hosts = [self.host_row(h, max(match(q, h["label"]), match(q, h["detail"])) if q else 0) for h in self.hosts]
        if q:
            hosts = sorted((r for r in hosts if r.score), key=lambda r: -r.score)
        rows += hosts
        typed = self.entry.get_text().strip()
        new = ssh_hosts.parse("ssh " + typed) if typed and " " not in typed else None
        if new and not any(h["label"].lower() == typed.lower() for h in self.hosts):
            d, port = new
            rows.insert(0, self.host_row(dict(key=f"{d}|{port}", dest=d, port=port, label=typed, saved=False,
                                              detail="a new connection", haskey=False, when=0), 1))
        if not q:
            rows += ["More",
                     R("do", "Copy my public key", os.path.basename(ssh_hosts.PUBKEY), G["key"],
                       data=lambda: copy(open(ssh_hosts.PUBKEY).read().strip(), "your public key")),
                     R("do", "Edit SSH config", "~/.ssh/config", G["edit"], data=lambda: self.edit_ssh_config(""))]
        return rows

    def start_forward(self, host, l, r, pw):
        """ssh -f -N -L l:localhost:r host, in the background (a typed password is handed to ssh
        once through ssh-askpass.sh, from a 0600 file it deletes); the forward is listed at the
        top of the SSH mode, where Enter stops it."""
        def work():
            env, f = dict(os.environ), ""
            if pw:
                fd, f = tempfile.mkstemp(prefix="ssh-menu.", dir=ssh_hosts.RUNTIME)
                os.write(fd, pw.encode())
                os.close(fd)
            env.update(SSH_ASKPASS=ASKPASS, SSH_ASKPASS_REQUIRE="force", SSH_MENU_PW=f)
            spec = f"{l}:localhost:{r}"
            args = self.ssh_args(host)
            try:
                res = subprocess.run(ssh_hosts.FWD + ["-L", spec, *args], env=env, capture_output=True, text=True,
                                     timeout=30, stdin=subprocess.DEVNULL)
                ok, err = res.returncode == 0, res.stderr
            except (OSError, subprocess.TimeoutExpired) as e:
                ok, err = False, str(e)
            if f and os.path.exists(f):
                os.remove(f)
            if not ok:
                notify(f"Couldn't forward port {l}",
                       "\n".join(x for x in err.splitlines() if not x.startswith("Warning"))[-300:], "dialog-warning")
                return
            ssh_hosts.remember(host["dest"], host["port"])
            pid = subprocess.run(["pgrep", "-nf", "^" + " ".join(ssh_hosts.FWD) + f" -L {spec} "],
                                 capture_output=True, text=True).stdout.strip()
            if pid:
                with open(ssh_hosts.FORWARDS, "a") as fh:
                    fh.write(f"{pid}\t{spec}\t{args[-1]}\n")
            act = subprocess.run(["notify-send", "-a", "SSH", "-i", "network-server", "-A", "open=Open in browser",
                                  f"Forwarding localhost:{l} → {host['label']}:{r}",
                                  "Stop it from Spotlight's SSH mode (type ssh and a space)"],
                                 capture_output=True, text=True).stdout.strip()
            if act == "open":
                hypr_exec(["xdg-open", f"http://localhost:{l}"])
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def ssh_args(h):
        return (["-p", h["port"]] if h["port"] else []) + [h["dest"]]

    def ssh_window(self, h):
        """The terminal window an open ssh login to h is in (up its parents), or None."""
        self.read_windows()
        by_pid = {c["pid"]: c for cls, cs in self.windows.items() if TERMINALS.search(cls) for c in cs}
        for pid in ssh_hosts.sessions().get(h["key"], []):
            while pid > 1:
                if pid in by_pid:
                    return by_pid[pid]
                try:
                    pid = int(open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[1])
                except (OSError, ValueError, IndexError):
                    break
        return None

    def ssh_remote_editor(self, h):
        """The editor's own SSH remote (VS Code, Windsurf, Cursor...): a new window on the host."""
        hypr_exec([EDITOR, "--new-window", "--remote", "ssh-remote+" + h["dest"]])

    def ssh_save(self, h):
        """A host from the history into ~/.ssh/config, under a name you can change right there."""
        alias = ssh_hosts.suggest_alias(h)
        line = ssh_hosts.save(h, alias)
        hypr_exec(["kitty", "--title", "ssh config", "nvim", f"+{line}", f"{HOME}/.ssh/config"])
        notify(f"Saved as {alias}", "Rename it on its Host line if you like", "network-server")

    def ssh_forget(self, h):
        threading.Thread(target=lambda: (ssh_hosts.forget(h), GLib.idle_add(self.after_forget, h)),
                         daemon=True).start()

    def after_forget(self, h):
        notify("Forgot " + h["label"], "Taken out of your SSH history and fish's", "edit-delete")
        self.hosts = ssh_hosts.hosts()
        if self.win.get_visible():
            self.search()
        return False

    def ssh_connect(self, h):
        ssh_hosts.remember(h["dest"], h["port"])
        hypr_exec(["kitty", "--title", f"ssh {h['label']}", "sh", "-c",
                   'kitten ssh "$@"; [ $? -eq 255 ] && { printf "\n\033[2mConnection failed · press any key to '
                   'close\033[0m"; read -rn1 _; }', "_", *self.ssh_args(h)])

    def ssh_files(self, h):
        url = f"sftp://{h['dest']}" + (f":{h['port']}" if h["port"] else "")
        hypr_exec([FILE_MANAGER, *(["--new-window"] if os.path.basename(FILE_MANAGER) == "dolphin" else []), url])

    @staticmethod
    def edit_ssh_config(alias):
        line = ""
        if alias:
            try:
                for n, ln in enumerate(open(f"{HOME}/.ssh/config"), 1):
                    if re.match(rf"^\s*Host\s+(.*\s)?{re.escape(alias)}(\s|$)", ln, re.I):
                        line = f"+{n}"
                        break
            except OSError:
                pass
        hypr_exec(["kitty", "--title", "ssh config", "nvim", *([line] if line else []), f"{HOME}/.ssh/config"])

    def ask_forward(self, h):
        self.fwd = {"host": h}
        self.set_chip("forward")

    def stop_forward(self, fw):
        pid = fw[0]
        if any(f[0] == pid for f in ssh_hosts.forwards()):     # still our ssh forward
            try:
                os.kill(pid, 15)
                notify("Stopped the port forward", f"localhost:{fw[1].split(':')[0]} → {fw[2]}", "network-wired")
            except OSError:
                pass
        self.search()
