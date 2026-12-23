"""SSH hosts for Spotlight's SSH mode (type "ssh" and a space):
hosts in ~/.ssh/config plus everything you've ssh'd into (the old SSH menu's history, kept, and fish's), most
recently used first; whether each is reachable now; and the port forwards that menu started.
The reachability cache lives in $XDG_RUNTIME_DIR."""
import os
import re
import shlex
import socket
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

HOME = os.path.expanduser("~")
RECENT = os.path.join(os.environ.get("XDG_STATE_HOME", f"{HOME}/.local/state"), "ssh-menu", "recent")
RUNTIME = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
STATUS = f"{RUNTIME}/ssh-menu-status"        # key <TAB> 1|0|?   (key = "dest|port")
FORWARDS = f"{RUNTIME}/ssh-menu-forwards"    # pid <TAB> local:localhost:remote <TAB> dest
FWD = ["ssh", "-f", "-N", "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=30"]
PUBKEY = f"{HOME}/.ssh/id_ed25519.pub"


def config_hosts():
    """[(alias, user@hostname, logs in with a key, port or "")] from ~/.ssh/config."""
    out, names, user, hn, key, port = [], [], "", "", False, ""

    def flush():
        for n in names:
            out.append((n, (user + "@" if user else "") + (hn or n), key, port))
    try:
        lines = open(f"{HOME}/.ssh/config").read().splitlines()
    except OSError:
        return out
    for ln in lines:
        f = ln.split()
        if not f or f[0].startswith("#"):
            continue
        k = f[0].lower()
        if k in ("host", "match"):
            flush()
            names = [n for n in f[1:] if k == "host" and not re.search(r"[*?!]", n)]
            user, hn, key, port = "", "", False, ""
        elif k == "hostname" and len(f) > 1:
            hn = f[1]
        elif k == "user" and len(f) > 1:
            user = f[1]
        elif k == "identityfile":
            key = True
        elif k == "port" and len(f) > 1:
            port = "" if f[1] == "22" else f[1]
    flush()
    return out


def parse(cmd):
    """"ssh -p 22 me@box" -> ("me@box", "22"), or None if it isn't a plain login."""
    try:
        t = shlex.split(cmd)
    except ValueError:
        return None
    i, port, dest = (2 if t[:1] == ["kitten"] else 1), "", ""
    while i < len(t):
        a = t[i]
        if a == "-p" and i + 1 < len(t):
            port, i = t[i + 1], i + 2
        elif a.startswith("-p") and len(a) > 2:
            port, i = a[2:], i + 1
        elif re.fullmatch(r"-[bcDEeFIiJLlmOoQRSWw]", a):
            i += 2
        elif a.startswith("-"):
            i += 1
        else:
            dest = a
            break
    dest = dest.removeprefix("ssh://")
    if ":" in dest:
        dest, port = dest.rsplit(":", 1)
    if not re.fullmatch(r"[A-Za-z0-9._@-]+", dest) or not re.fullmatch(r"[0-9]*", port):
        return None
    return dest, port


def history():
    """[(epoch, ssh command)]: connections made from here, then fish's history."""
    out = []
    try:
        for ln in open(RECENT):
            when, _, cmd = ln.rstrip("\n").partition("\t")
            if when.isdigit():
                out.append((int(when), cmd))
    except OSError:
        pass
    try:
        lines = open(f"{HOME}/.local/share/fish/fish_history", errors="replace").read().splitlines()
        for i, ln in enumerate(lines):
            m = re.match(r"^- cmd: ((?:kitten )?ssh .*)$", ln)
            if m and i + 1 < len(lines) and (w := re.match(r"^  when: (\d+)", lines[i + 1])):
                out.append((int(w.group(1)), m.group(1)))
    except OSError:
        pass
    return out


_cache = {"stamp": None, "hosts": [], "alias": {}}


def hosts():
    """Saved hosts first, then the 20 most recent others; each group most recently used first.
    [{key, dest, port, label, saved, detail, haskey, when, count (connections in the history)}].
    Worked out again only when
    ~/.ssh/config, the history or fish's history changed (fish's is big)."""
    stamp = []
    for f in (f"{HOME}/.ssh/config", RECENT, f"{HOME}/.local/share/fish/fish_history"):
        try:
            stamp.append(os.stat(f).st_mtime)
        except OSError:
            stamp.append(0)
    if stamp != _cache["stamp"]:
        _cache.update(stamp=stamp, hosts=_hosts())
    return [dict(h) for h in _cache["hosts"]]


def key_for(dest, port):
    """The key of the host a connection to dest[:port] is: a saved alias when it's one."""
    alias = _cache["alias"].get(f"{dest}|{port}")
    return f"{alias}|" if alias else f"{dest}|{port}"


def _hosts():
    by, alias_for = {}, {}
    _cache["alias"] = alias_for
    for alias, uh, key, cport in config_hosts():
        k = f"{alias}|"
        by.setdefault(k, dict(key=k, dest=alias, port="", label=alias, saved=True, detail=uh, haskey=key, when=0))
        alias_for[f"{alias}|"] = alias                 # dest|port -> the saved host it is
        alias_for[f"{uh.split('@')[-1]}|{cport}"] = alias
        alias_for[f"{uh}|{cport}"] = alias
        if "@" in uh:                                   # "ssh me@alias" is the saved host too
            alias_for[uh.split("@")[0] + "@" + alias + "|"] = alias
    for when, cmd in history():
        p = parse(cmd)
        if not p:
            continue
        d, port = p
        if f"{d}|{port}" in alias_for:
            d, port = alias_for[f"{d}|{port}"], ""
        k = f"{d}|{port}"
        h = by.setdefault(k, dict(key=k, dest=d, port=port, label=f"{d}:{port}" if port else d, saved=False,
                                  detail="", haskey=False, when=0))
        h["when"] = max(h["when"], when)
        h["count"] = h.get("count", 0) + 1
    saved = sorted((h for h in by.values() if h["saved"]), key=lambda h: -h["when"])
    other = sorted((h for h in by.values() if not h["saved"]), key=lambda h: -h["when"])[:20]
    return saved + other


def status():
    """{key: True / False / None (behind a jump host)} from the last check."""
    out = {}
    try:
        for ln in open(STATUS):
            k, _, s = ln.rstrip("\n").partition("\t")
            out[k] = {"1": True, "0": False}.get(s)
    except OSError:
        pass
    return out


def probe_all(hs):
    """Check every host's ssh port at once (~2 s at most); returns and caches the result."""
    def probe(h):
        host, port = h["dest"].split("@")[-1], h["port"] or "22"
        if h["saved"]:                              # let ssh resolve HostName / Port / ProxyJump
            try:
                cfg = subprocess.run(["ssh", "-G", *(["-p", h["port"]] if h["port"] else []), h["dest"]],
                                     capture_output=True, text=True, timeout=2).stdout
            except (OSError, subprocess.TimeoutExpired):
                cfg = ""
            if re.search(r"^(proxyjump|proxycommand) ", cfg, re.M | re.I):
                return h["key"], None
            host = (re.search(r"^hostname (\S+)", cfg, re.M) or [None, host])[1]
            port = (re.search(r"^port (\S+)", cfg, re.M) or [None, port])[1]
        try:
            socket.create_connection((host, int(port)), timeout=2).close()
            return h["key"], True
        except (OSError, ValueError):
            return h["key"], False
    if not hs:
        return {}
    with ThreadPoolExecutor(max_workers=16) as ex:
        res = dict(ex.map(probe, hs))
    old = status()
    old.update(res)
    try:
        with open(STATUS + ".tmp", "w") as f:
            f.writelines(f"{k}\t{'1' if v else '0' if v is False else '?'}\n" for k, v in old.items())
        os.replace(STATUS + ".tmp", STATUS)
    except OSError:
        pass
    return res


def forwards():
    """Running port forwards started from Spotlight: [(pid, "local:localhost:remote", dest)]."""
    out = []
    try:
        for ln in open(FORWARDS):
            pid, spec, dest = (ln.rstrip("\n").split("\t") + ["", "", ""])[:3]
            try:
                argv = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0")[:-1]
            except OSError:
                continue
            argv = [a.decode(errors="replace") for a in argv]
            if argv[:len(FWD)] == FWD and argv and argv[-1] == dest:
                out.append((int(pid), spec, dest))
    except OSError:
        pass
    return out


def remember(dest, port):
    os.makedirs(os.path.dirname(RECENT), exist_ok=True)
    with open(RECENT, "a") as f:
        f.write(f"{int(time.time())}\tssh {'-p ' + port + ' ' if port else ''}{dest}\n")


def short(host):
    """How a host reads in a list: box.tail1234.ts.net -> box, printer.local -> printer."""
    return re.sub(r"\.(tail[0-9a-f]+\.ts\.net|local|lan|home)$", "", host)


def sessions():
    """{host key: [pid]} of the ssh logins open now (not port forwards or other ssh -N / -f)."""
    out = {}
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/comm") as f:
                if f.read().strip() != "ssh":
                    continue
            argv = open(f"/proc/{pid}/cmdline", "rb").read().decode(errors="replace").split("\0")[:-1]
        except OSError:
            continue
        i = next((n for n, a in enumerate(argv) if os.path.basename(a) == "ssh"), None)
        if i is None or _no_login(argv[i + 1:]):
            continue
        p = parse(shlex.join(argv[i:]))
        if p:
            out.setdefault(key_for(*p), []).append(int(pid))
    return out


def _no_login(args):
    """ssh's options (before the host) ask for no shell: -N, -f (port forwards), -W (a jump), -T or -s
    (no terminal: git, editors' and apps' remote helpers)."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        a = args[i]
        if a == "--":
            break
        if re.fullmatch(r"-[bcDEeFIiJLlmOoQRSWw]", a):
            if a == "-W":
                return True
            i += 2
            continue
        if not a.startswith("-o") and re.fullmatch(r"-[A-Za-z]*[NfWTs][A-Za-z]*", a):
            return True
        i += 1
    return False


def save(h, alias):
    """Adds h (a host from the history) to ~/.ssh/config as `alias`; returns the line its Host is on."""
    user, _, host = h["dest"].rpartition("@")
    block = [f"Host {alias}", f"    HostName {host}"] + ([f"    User {user}"] if user else []) + \
        ([f"    Port {h['port']}"] if h["port"] else [])
    path = f"{HOME}/.ssh/config"
    try:
        text = open(path).read()
    except OSError:
        text = ""
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    lead = ("" if not text or text.endswith("\n\n") else "\n" if text.endswith("\n") else "\n\n")
    with open(path, "a") as f:
        f.write(lead + "\n".join(block) + "\n")
    os.chmod(path, 0o600)
    return (text + lead).count("\n") + 1


def suggest_alias(h):
    """A name for a history host: its short name, or the IP's last part ("box-112")."""
    user, _, host = h["dest"].rpartition("@")
    name = short(host) if not re.fullmatch(r"[0-9.]+", host) else "box-" + host.split(".")[-1]
    taken = {a for a, *_ in config_hosts()}
    alias, n = name, 2
    while alias in taken:
        alias, n = f"{name}-{n}", n + 1
    return alias


def forget(h):
    """Takes a history host out of the history: Spotlight's own and fish's."""
    try:
        lines = open(RECENT).read().splitlines(keepends=True)
        keep = [ln for ln in lines if not ((p := parse(ln.rstrip("\n").partition("\t")[2])) and key_for(*p) == h["key"])]
        if len(keep) != len(lines):
            with open(RECENT + ".tmp", "w") as f:
                f.writelines(keep)
            os.replace(RECENT + ".tmp", RECENT)
    except OSError:
        pass
    cmds = {cmd for _, cmd in history() if (p := parse(cmd)) and key_for(*p) == h["key"]}
    for cmd in cmds:                              # fish keeps its history file in step itself
        subprocess.run(["fish", "-c", "history delete --exact --case-sensitive -- $argv[1]", cmd],
                       capture_output=True, timeout=5)
    _cache["stamp"] = None
