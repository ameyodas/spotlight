"""Git projects under ~/dev (`[projects] root` in the config), for Spotlight's Projects mode (type "#"):
where each one stands in git, and what it's built with (its icon)."""
import json
import os
import re
import subprocess
import time
from collections import Counter

HOME = os.path.expanduser("~")
from config import PROJECTS_ROOT as ROOT, PROJECTS_SHOWN  # noqa: E402   ~/dev unless the config says otherwise

GIT_ENV = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}   # never rewrite .git/index, whose mtime is the recency signal
DEFAULT_BRANCHES = ("main", "master", "trunk", "develop")


class Project:
    """path; when (last git activity, epoch); branch; changed (files); ahead / behind its upstream
    (None without one); group (the folder under the root it sits in, if it isn't directly there);
    icon (a key of common.G) and stack (["Python", "FastAPI", "Docker"])."""
    __slots__ = ("path", "when", "branch", "changed", "ahead", "behind", "group", "icon", "stack")

    def __init__(self, path, when=0, branch=""):
        self.path, self.when, self.branch = path, when, branch
        self.changed, self.ahead, self.behind = 0, None, None
        rel = os.path.relpath(os.path.dirname(path), ROOT)
        self.group = "" if rel == "." or rel.startswith("..") else rel
        self.icon, self.stack = "repo", []

    @property
    def name(self):
        return os.path.basename(self.path)

    @property
    def shown_path(self):
        """The path under the root as the config names it: ~/dev/x when ~/dev is a link elsewhere."""
        rel = os.path.relpath(self.path, ROOT)
        return self.path if rel.startswith("..") else os.path.join(PROJECTS_SHOWN, rel)

    @property
    def side_branch(self):
        """The branch, when it's worth saying (not main / master)."""
        return "" if self.branch in DEFAULT_BRANCHES else self.branch


# ── what a project is built with ───────────────────────────────────────────────

# package.json dependencies, the first found names the project: (dependency, icon or "", label)
JS_FRAMEWORKS = [("next", "nextjs", "Next.js"), ("nuxt", "nuxt", "Nuxt"), ("@sveltejs/kit", "svelte", "SvelteKit"),
                 ("svelte", "svelte", "Svelte"), ("astro", "astro", "Astro"), ("@angular/core", "angular", "Angular"),
                 ("vue", "vue", "Vue"), ("solid-js", "solid", "Solid"), ("react", "react", "React"),
                 ("electron", "", "Electron"), ("express", "", "Express"), ("hono", "", "Hono")]
# words in pyproject.toml / setup.py / requirements*.txt: (pattern, icon or "", label)
PY_FRAMEWORKS = [(r"django", "django", "Django"), (r"fastapi", "", "FastAPI"), (r"flask", "", "Flask"),
                 (r"streamlit", "", "Streamlit"), (r"torch", "", "PyTorch"), (r"tensorflow", "", "TensorFlow"),
                 (r"jax", "", "JAX"), (r"langchain", "", "LangChain"), (r"pygobject", "", "GTK")]
# a file at the top that names the language: (file, icon, label)
MARKERS = [("Cargo.toml", "rust", "Rust"), ("go.mod", "go", "Go"), ("deno.json", "deno", "Deno"),
           ("pubspec.yaml", "flutter", "Flutter"), ("Package.swift", "swift", "Swift"),
           ("build.gradle.kts", "kotlin", "Kotlin"), ("composer.json", "php", "PHP"), ("main.tf", "terraform", "Terraform")]
# no marker file: the language most of the tracked files are in. extension: (icon, label)
EXTS = {"py": ("python", "Python"), "ts": ("typescript", "TypeScript"), "tsx": ("typescript", "TypeScript"),
        "js": ("javascript", "JavaScript"), "jsx": ("javascript", "JavaScript"), "mjs": ("javascript", "JavaScript"),
        "rs": ("rust", "Rust"), "go": ("go", "Go"), "lua": ("lua", "Lua"), "sh": ("shell", "Shell"),
        "bash": ("shell", "Shell"), "fish": ("shell", "Shell"), "zsh": ("shell", "Shell"), "c": ("c", "C"),
        "h": ("c", "C"), "cpp": ("cpp", "C++"), "cc": ("cpp", "C++"), "hpp": ("cpp", "C++"),
        "ipynb": ("notebook", "Jupyter"), "java": ("java", "Java"), "kt": ("kotlin", "Kotlin"),
        "swift": ("swift", "Swift"), "rb": ("ruby", "Ruby"), "php": ("php", "PHP"), "cs": ("csharp", "C#"),
        "html": ("html", "HTML"), "css": ("css", "CSS"), "scss": ("css", "CSS"), "tex": ("latex", "LaTeX"),
        "sql": ("database", "SQL"), "tf": ("terraform", "Terraform")}
DOC_EXTS = ("md", "mdx", "rst", "txt", "org")              # more of these than code: a repo of writing
DOCKER = {"Dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"}

_stacks = {}                                               # path -> (checked at, icon, labels)


def _read(path, limit=200_000):
    try:
        with open(path, errors="replace") as f:
            return f.read(limit)
    except OSError:
        return ""


def stack(path):
    """(icon, up to 3 labels) for what the project is built with; looked at again every 10 minutes."""
    hit = _stacks.get(path)
    if hit and time.time() - hit[0] < 600:
        return hit[1], hit[2]
    try:
        top = set(os.listdir(path))
    except OSError:
        top = set()
    icon, labels = _stack(path, top)
    labels = labels[:2 if top & DOCKER else 3] + (["Docker"] if top & DOCKER else [])
    _stacks[path] = (time.time(), icon, labels)
    return icon, labels


def _stack(path, top):
    join = lambda n: os.path.join(path, n)  # noqa: E731
    if "package.json" in top:
        try:
            pkg = json.loads(_read(join("package.json")))
            deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        except (ValueError, AttributeError):
            deps = {}
        icon, lang = ("typescript", "TypeScript") if "tsconfig.json" in top or "typescript" in deps \
            else ("javascript", "JavaScript")
        for dep, fw_icon, label in JS_FRAMEWORKS:
            if dep in deps:
                return fw_icon or icon, [lang, label] + (["Tailwind"] if "tailwindcss" in deps else [])
        return icon, [lang, "Node"]
    py = [n for n in top if n in ("pyproject.toml", "setup.py", "Pipfile")
          or (n.startswith("requirements") and n.endswith(".txt"))]
    if py:
        text = "\n".join(_read(join(n)) for n in sorted(py)).lower()
        found = [(icon, label) for pat, icon, label in PY_FRAMEWORKS
                 if re.search(r"(^|[\s\"'\[,])(" + pat + r")(?![a-z])", text, re.M)]
        return next((i for i, _ in found if i), "python"), ["Python"] + [label for _, label in found[:2]]
    for name, icon, label in MARKERS:
        if name in top:
            return icon, [label]
    try:
        files = subprocess.run(["git", "-C", path, "ls-files"], capture_output=True, text=True, timeout=3,
                               env=GIT_ENV).stdout.splitlines()
    except (OSError, subprocess.TimeoutExpired):
        files = []
    exts = Counter(os.path.splitext(f)[1].lstrip(".").lower() for f in files)
    langs = Counter()
    for ext, n in exts.items():
        if ext in EXTS:
            langs[EXTS[ext]] += n
    main = [lang for lang, n in langs.most_common(3) if n >= max(2, 0.15 * sum(langs.values()))]
    if any(f.startswith(".config/") for f in files):       # a dotfiles repo
        return "dotfiles", ["Dotfiles"] + [label for _, label in main[:2]]
    docs = sum(exts[e] for e in DOC_EXTS)
    if docs >= 2 and docs >= sum(langs.values()):            # more writing than code
        return "docs", ["Docs"] + [label for _, label in main[:1]]
    if main:
        return main[0][0], [label for _, label in main[:2]]
    return "repo", []


# ── the scan ───────────────────────────────────────────────────────────────────

def git_state(p):
    """Fills in p's branch, changed files and ahead / behind, from one `git status`."""
    try:
        out = subprocess.run(["git", "-C", p.path, "status", "--porcelain=v2", "--branch"], capture_output=True,
                             text=True, timeout=3, env=GIT_ENV).stdout
    except (OSError, subprocess.TimeoutExpired):
        return
    for ln in out.splitlines():
        if ln.startswith("# branch.head "):
            head = ln[len("# branch.head "):]
            p.branch = "detached" if head == "(detached)" else head
        elif ln.startswith("# branch.ab "):
            a, b = ln[len("# branch.ab "):].split()
            p.ahead, p.behind = int(a), -int(b)
        elif ln.strip() and not ln.startswith("#"):
            p.changed += 1


def scan(limit=None):
    """[Project], newest first; `limit` keeps only the newest few (git status is the slow part).
    .git/index changes on most git activity (HEAD when there's no index yet)."""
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
        head = _read(os.path.join(g, "HEAD"), 200).strip()
        branch = head.removeprefix("ref: refs/heads/") if head.startswith("ref:") else "detached" if head else "?"
        repos.append(Project(g[: -len("/.git")], t, branch))
    repos.sort(key=lambda r: -r.when)
    if limit is not None:
        repos = repos[:limit]
    for p in repos:
        git_state(p)
        p.icon, p.stack = stack(p.path)
    return repos


def ago(t):
    s = max(0, time.time() - t)
    for size, unit in ((86400 * 365, "y"), (86400 * 30, "mo"), (86400, "d"), (3600, "h"), (60, "m")):
        if s >= size:
            return f"{int(s // size)}{unit}"
    return "now"
