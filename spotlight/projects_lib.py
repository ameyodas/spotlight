"""Git projects under ~/dev (`[projects] root` in the config), for Spotlight's Projects mode (type "#")."""
import os
import subprocess
import time

HOME = os.path.expanduser("~")
from config import PROJECTS_ROOT as ROOT  # noqa: E402   ~/dev unless the config says otherwise


def scan(limit=None):
    """[(path, last activity epoch, branch, changed files)], newest first; `limit` keeps only the
    newest few (git status is the slow part). .git/index changes on most git activity (HEAD when
    there's no index yet)."""
    try:
        out = subprocess.run(["fd", "-H", "-t", "d", "^\\.git$", ROOT, "--max-depth", "4",
                              "--exclude", "node_modules"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    repos = []
    for g in out.split():
        g = g.rstrip("/")
        t = 0
        for f in ("index", "HEAD"):
            try:
                t = os.stat(os.path.join(g, f)).st_mtime
                break
            except OSError:
                pass
        try:
            with open(os.path.join(g, "HEAD")) as f:
                head = f.read().strip()
            branch = head.removeprefix("ref: refs/heads/") if head.startswith("ref:") else "detached"
        except OSError:
            branch = "?"
        repos.append([g[: -len("/.git")], t, branch, 0])
    repos.sort(key=lambda r: -r[1])
    if limit is not None:
        repos = repos[:limit]
    for r in repos:
        try:
            # GIT_OPTIONAL_LOCKS=0: never rewrite .git/index, whose mtime is the recency signal
            st = subprocess.run(["git", "-C", r[0], "status", "--porcelain"], capture_output=True, text=True,
                                timeout=3, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
            r[3] = len([ln for ln in st.stdout.splitlines() if ln.strip()])
        except (OSError, subprocess.TimeoutExpired):
            pass
    return [tuple(r) for r in repos]


def ago(t):
    s = max(0, time.time() - t)
    for size, unit in ((86400 * 365, "y"), (86400 * 30, "mo"), (86400, "d"), (3600, "h"), (60, "m")):
        if s >= size:
            return f"{int(s // size)}{unit}"
    return "now"
