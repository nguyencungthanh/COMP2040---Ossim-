#!/usr/bin/env python3
"""Build the demo page: run ossim and put the outputs into tools/viewer.html.

    python3 tools/build_viewer.py                 # the prepared runs, or: make viewer
    python3 tools/build_viewer.py --run "workloads/mixed.txt --sched mlfq --frames 6"

The result is one HTML file that opens without a server or network. Every
--run adds a run of your own before the prepared ones. Python standard
library only.
"""
import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RR = "--sched rr --quantum 2 --no-paging"
TWO, THREE, GUARD = ("workloads/%s.txt %s" % (n, RR) for n in ("deadlock", "deadlock_three", "deadlock_guard"))

# (title, what to look at, arguments of ossim)
RUNS = [
    ("1. Deadlock, no recovery", "A holds R1 and wants R2, B holds R2 and wants R1. The check reports them, nothing is done, and both wait forever.",
     TWO + " --deadlock-every 5 --max-ticks 30"),
    ("2. Recovery by killing a victim", "Same workload. B is killed, so A can finish, but B's work never completes.",
     TWO + " --deadlock-every 5 --deadlock-recovery highest-pid"),
    ("3. Recovery by restarting the victim", "Same workload. B is rolled back to its start and arrives again: all three finish, at the cost of the 4 ticks B had run.",
     TWO + " --deadlock-every 5 --deadlock-recovery highest-pid --deadlock-action restart"),
    ("4. The same, when a check costs 2 ticks", "Same as run 3 with --detect-cost 2. The kernel ticks marked D delay every process.",
     TWO + " --deadlock-every 5 --deadlock-recovery highest-pid --deadlock-action restart --detect-cost 2"),
    ("5. Three-process cycle, least-cpu victim", "The process that has run the least is restarted.",
     THREE + " --deadlock-every 5 --deadlock-recovery least-cpu --deadlock-action restart"),
    ("6. Repeated deadlock without the guard", "The cycle forms twice and C is the victim both times.",
     GUARD + " --deadlock-every 1 --deadlock-recovery highest-pid --deadlock-action restart --no-victim-guard"),
    ("7. Repeated deadlock with the guard", "The second rollback goes to B, because C was already rolled back once.",
     GUARD + " --deadlock-every 1 --deadlock-recovery highest-pid --deadlock-action restart"),
    ("8. Repeated deadlock, min-cost victim", "An earlier rollback counts as 4 ticks. At t=19 B and C cost the same (7), so the larger pid C is chosen and less work is lost than in run 7.",
     GUARD + " --deadlock-every 1 --deadlock-recovery min-cost --deadlock-action restart"),
    ("9. Semaphores: producer and consumer", "The consumer blocks on `full` until the producer has put an item in the buffer.",
     "workloads/producer_consumer.txt --sched rr --quantum 2 --no-paging"),
    ("10. Scheduling with I/O: MLFQ", "Six processes with CPU bursts and I/O.",
     "workloads/arrivals.txt --sched mlfq --quantum 2 --no-paging"),
    ("11. Paging, disk and a lock together", "Kernel ticks marked K are page faults; the process then waits for the disk.",
     "workloads/mixed.txt --sched rr --quantum 3 --frames 6"),
]


def simulate(title, note, args):
    cmd = ["./ossim"] + shlex.split(args)
    p = subprocess.run(cmd + ["--trace", "--gantt"], cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if p.returncode:
        sys.exit("build_viewer.py: %s failed:\n%s" % (" ".join(cmd), p.stdout))
    return {"title": title, "note": note, "command": " ".join(cmd), "output": p.stdout}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", action="append", default=[], metavar="ARGS", help="workload and options for ossim, in one string")
    ap.add_argument("-o", "--output", default="reports/viewer.html")
    ns = ap.parse_args()
    runs = [simulate(a, "", a) for a in ns.run] + [simulate(*r) for r in RUNS]
    page = (ROOT / "tools/viewer.html").read_text(encoding="utf-8")
    slot = "/*RUNS*/[]"
    if page.count(slot) != 1:
        sys.exit("build_viewer.py: the runs block is missing in tools/viewer.html")
    # "<" would allow "</script>" inside the data; \u003c is the same character in JSON.
    page = page.replace(slot, json.dumps(runs).replace("<", "\\u003c"))
    out = Path(ns.output) if Path(ns.output).is_absolute() else ROOT / ns.output
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print("wrote %s (%d runs, %d KB)" % (out, len(runs), len(page) // 1024))


if __name__ == "__main__":
    main()
