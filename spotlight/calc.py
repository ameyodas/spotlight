"""The calculator: one resident qalc, answers in a few ms."""
import queue
import re
import shutil
import subprocess
import threading

from gi.repository import GLib


class Calc:
    END = '"@@end@@"'

    def __init__(self, on_result):
        self.on_result, self.jobs = on_result, queue.Queue()
        self.ok = shutil.which("qalc") is not None
        if self.ok:
            threading.Thread(target=self.work, daemon=True).start()

    def ask(self, expr):
        self.jobs.put(expr)

    @staticmethod
    def plain(expr):
        """Everyday wording to qalc's: "5596 inch in meter" converts (qalc reads a bare "in" as inches,
        so it would multiply), "15% of 2400" multiplies."""
        q = re.sub(r"(\d+(?:\.\d+)?)\s*%\s+of\s+", r"\1% * ", expr.replace("\n", " "))
        if not re.search(r"\s(to|->|→)\s", q):
            m = re.match(r"^(.*\S)\s+(?:in|into|as)\s+([A-Za-z°$€£₹µ][^+*/=^]*)$", q)   # "in <unit>" at the end
            if m:
                q = f"{m.group(1)} to {m.group(2)}"
        return q

    def work(self):
        proc = None
        while True:
            expr = self.jobs.get()
            while not self.jobs.empty():                 # only the latest matters
                expr = self.jobs.get()
            try:
                if proc is None or proc.poll() is not None:
                    proc = subprocess.Popen(["qalc", "-t", "-s", "color 0"], stdin=subprocess.PIPE,
                                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
                q = self.plain(expr)
                proc.stdin.write(q + "\n" + self.END + "\n")
                proc.stdin.flush()
                out = []
                while True:
                    line = proc.stdout.readline()
                    if not line or ("@@end@@" in line and not line.startswith(">")):
                        break
                    out.append(line)
                lines = [re.sub(r"\x1b\[[0-9;]*m", "", ln).strip() for ln in out
                         if ln.strip() and not ln.startswith(">")]
                err = [ln for ln in lines if ln.lower().startswith(("error", "warning"))]
                res = [ln for ln in lines if ln not in err]
                GLib.idle_add(self.on_result, expr, res[-1] if res else "", "; ".join(err))
            except (OSError, ValueError):
                proc = None
                GLib.idle_add(self.on_result, expr, "", "The calculator stopped; try again")
