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
from config import ASKPASS, FILE_MANAGER, HOME
from common import G, R, copy, match, notify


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
        self.hosts, self.host_on = ssh_hosts.hosts(), ssh_hosts.status()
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

    def project_row(self, pr, score=0.0):
        path, t, branch, changed = pr
        meta = " · ".join(x for x in (branch, ago(t) if t else "") if x)
        return R("project", os.path.basename(path), meta, G["repo"], key="project:" + path, data=pr, score=score)

    def project_rows(self, q):
        rows = [self.project_row(pr, match(q, os.path.basename(pr[0])) if q else 0) for pr in self.projects]
        if q:
            rows = sorted((r for r in rows if r.score), key=lambda r: -r.score)
        return rows or ["Looking for git repos under ~/dev…" if not self.projects else "No project matches"]

    def host_row(self, h, score=0.0):
        when = ago(h["when"]) + " ago" if h["when"] else ""
        meta = " · ".join(x for x in ((h["detail"] if h["saved"] else ""), when) if x)
        r = R("host", h["label"], meta, G["server"] if h["saved"] else G["history"], key="host:" + h["key"],
              data=h, score=score)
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
