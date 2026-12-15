"""The files index: the folders in the config (`[files]`), a few levels deep, kept in
~/.cache/spotlight/files.txt. With `watch` on (the default) every folder in the index is watched
(GIO, inotify underneath: one watch per folder, ~100-200 of them), and anything added, removed or
renamed there re-indexes it a moment later; otherwise it's re-indexed every ten minutes."""
import os
import subprocess
import threading
import time

from gi.repository import Gio, GLib

from config import CACHE, FILES, FILE_DEPTH, FILE_DIRS, FILE_WATCH, HOME

SKIP = {"node_modules", ".git", "__pycache__", "target", ".venv"}     # never indexed (fd --exclude)
QUIET_MS = 1500          # re-index this long after the last change...
MIN_GAP = 5.0            # ...and at most this often (a build writing hundreds of files is one re-index)
EVENTS = {Gio.FileMonitorEvent.CREATED, Gio.FileMonitorEvent.DELETED, Gio.FileMonitorEvent.MOVED_IN,
          Gio.FileMonitorEvent.MOVED_OUT, Gio.FileMonitorEvent.RENAMED}


def roots():
    return [p for p in (os.path.join(HOME, os.path.expanduser(d)) for d in FILE_DIRS) if os.path.isdir(p)]


class FilesMixin:

    def load_files(self):
        try:
            with open(FILES) as f:
                paths = f.read().splitlines()
        except OSError:
            paths = []
        self.files = [(p.rstrip("/"), os.path.basename(p.rstrip("/")).lower()) for p in paths if p]
        self.files_at = time.time()
        if FILE_WATCH:
            self.watch_files()

    def scan_files(self):
        """The files index (~0.1 s), kept for next time. Runs in a thread."""
        self.scanned_at = time.monotonic()
        dirs = roots()
        if not dirs:
            return
        excludes = [a for s in sorted(SKIP) for a in ("--exclude", s)]
        try:
            out = subprocess.run(["fd", ".", *dirs, "--max-depth", str(FILE_DEPTH), "--absolute-path", *excludes,
                                  "--max-results", "12000"], cwd=HOME,
                                 capture_output=True, text=True, timeout=20).stdout
        except (OSError, subprocess.TimeoutExpired):
            return
        os.makedirs(CACHE, exist_ok=True)
        with open(FILES + ".tmp", "w") as f:
            f.write(out)
        os.replace(FILES + ".tmp", FILES)
        GLib.idle_add(lambda: (self.load_files(), False)[1])

    def files_stale(self):
        """On show: re-index if nothing keeps the index fresh and it's old."""
        return not FILE_WATCH and time.time() - getattr(self, "files_at", 0) > 600

    # ── watching

    def watch_files(self):
        """Watch the roots and every folder something in the index sits in (main thread)."""
        if not hasattr(self, "monitors"):
            self.monitors, self.rescan_timer = {}, 0
        want = set(roots()) | {os.path.dirname(p) for p, _ in self.files}
        for gone in set(self.monitors) - want:
            self.monitors.pop(gone).cancel()
        for d in want - set(self.monitors):
            try:
                m = Gio.File.new_for_path(d).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
            except GLib.Error:
                continue                                  # gone already, or no permission
            m.connect("changed", self.on_file_event)
            self.monitors[d] = m

    def on_file_event(self, _monitor, f, other, event):
        if event not in EVENTS:
            return                                        # a file's contents changing doesn't change the index
        names = [x.get_basename() for x in (f, other) if x is not None]
        if all(n.startswith(".") or n in SKIP or n.endswith(("~", ".part", ".crdownload", ".tmp")) for n in names):
            return                                        # hidden, skipped, or a file still being written
        if self.rescan_timer:
            GLib.source_remove(self.rescan_timer)
        wait = max(QUIET_MS, int((getattr(self, "scanned_at", 0.0) + MIN_GAP - time.monotonic()) * 1000))
        self.rescan_timer = GLib.timeout_add(wait, self.rescan)

    def rescan(self):
        self.rescan_timer = 0
        threading.Thread(target=self.scan_files, daemon=True).start()
        return False
