#!/usr/bin/env python3
"""Run reproducible ossim experiment grids and retain their inputs and output."""
import argparse
import csv
import itertools
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DEFAULT = Path("reports/experiments")
SUMMARY_KEYS = "ticks finished aborted cpu_busy utilization throughput context_switches avg_turnaround avg_waiting avg_response mem_refs page_faults evictions fault_rate frame_waits disk_requests head_movement avg_disk_wait recoveries recovery_lost_cpu avg_fault_service deadlock_checks deadlocks avg_detection_delay detection_cpu rollbacks max_rollbacks".split()
SUMMARY_RE = re.compile(r"\b(" + "|".join(SUMMARY_KEYS) + r")=([^\s]+)")
DEADLOCK_RE = re.compile(r"DEADLOCK t=(\d+) pids: ([\d ]+)")
RECOVERY_RE = re.compile(r"RECOVERY t=(\d+) policy=([^ ]+) victim=(\d+) lost_cpu=(\d+)")


def rel(path):
    """Path as given to a command run in ROOT: relative inside the repository."""
    path = Path(path)
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def run(cmd, *, expect=None, allow_warning=False, must_unfinish=False):
    p = subprocess.run(cmd, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out = p.stdout
    if p.returncode:
        raise RuntimeError("command failed (%d): %s\n%s" % (p.returncode, " ".join(map(str, cmd)), out))
    if "WARNING" in out and not allow_warning:
        raise RuntimeError("unexpected WARNING: %s\n%s" % (" ".join(map(str, cmd)), out))
    summaries = dict(SUMMARY_RE.findall(out))
    if not summaries or "finished" not in summaries:
        raise RuntimeError("missing simulator summary: %s\n%s" % (" ".join(map(str, cmd)), out))
    if expect is not None and summaries["finished"] != expect:
        raise RuntimeError("expected finished=%s, got %s: %s\n%s" % (expect, summaries["finished"], " ".join(map(str, cmd)), out))
    if must_unfinish and summaries["finished"].split("/")[0] == summaries["finished"].split("/")[1]:
        raise RuntimeError("expected unfinished deadlock run: %s\n%s" % (" ".join(map(str, cmd)), out))
    dl = DEADLOCK_RE.search(out)
    rec = RECOVERY_RE.search(out)
    row = {k: summaries.get(k, "") for k in SUMMARY_KEYS}
    row.update(deadlock_tick=dl.group(1) if dl else "", deadlock_pids=dl.group(2).strip() if dl else "",
               recovery_tick=rec.group(1) if rec else "", recovery_policy=rec.group(2) if rec else "",
               victim=rec.group(3) if rec else "", victim_lost_cpu=rec.group(4) if rec else "",
               command=" ".join(map(str, cmd)), warning="WARNING" in out)
    return row, out


def run_all(cmds):
    """Rows of independent runs, in the order given. A stalled run is kept, not dropped."""
    with ThreadPoolExecutor(4) as pool:
        return [row for row, _ in pool.map(lambda c: run(c, allow_warning=True), cmds)]


def generate(args, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["python3", "tools/generate_workload.py"] + args + ["--output", rel(path)]
    p = subprocess.run(cmd, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if p.returncode:
        raise RuntimeError("generator failed (%d): %s\n%s" % (p.returncode, " ".join(cmd), p.stdout))
    return path


def save_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)


def md_table(headers, rows):
    return "| " + " | ".join(headers) + " |\n|" + "|".join(["---"] * len(headers)) + "|\n" + "\n".join("| " + " | ".join(str(x) for x in row) + " |" for row in rows)


def generate_specs(out, quick, selected):
    wd = out / "workloads"
    specs = {}
    io = ["0.0", "1.0"] if quick else ["0.0", "0.25", "0.5", "0.75", "1.0"]
    if "e1" in selected:
        for p in io:
            specs["e1_"+p] = ("e1_io_"+p+".txt", ["--seed","42","--processes","12","--bursts","4","--burst-min","2","--burst-max","12","--arrival-max","20","--io-probability",p,"--io-min","2","--io-max","8","--pages","12","--hot-pages","3","--locality","0.85","--disk-probability","0"])
    if "e2" in selected:
        specs["e2"] = ("e2_quantum.txt", ["--seed","7","--processes","6","--bursts","4","--burst-min","2","--burst-max","8","--arrival-max","12","--io-probability","0.5","--io-min","2","--io-max","8","--pages","8","--hot-pages","3","--locality","0.8","--disk-probability","0"])
    if "e3" in selected:
        specs["e3"] = ("e3_thrash.txt", ["--seed","99","--processes","6","--bursts","4","--burst-min","8","--burst-max","16","--arrival-max","10","--io-probability","0.3","--io-min","2","--io-max","6","--pages","16","--hot-pages","2","--locality","0.5","--disk-probability","0"])
    if "e5" in selected:
        for pattern in ["random", "local", "sequential"]:
            specs["e5_"+pattern] = ("e5_disk_"+pattern+".txt", ["--seed","123","--processes","10","--bursts","4","--burst-min","2","--burst-max","12","--arrival-max","20","--io-probability","0.2","--io-min","2","--io-max","8","--pages","12","--hot-pages","3","--locality","0.8","--disk-probability","0.8","--disk-pattern",pattern])
    paths = {}
    for key, (name, args) in specs.items(): paths[key] = generate(args, wd/name)
    return paths


E4B_ARGS = ["--processes","8","--bursts","4","--burst-min","2","--burst-max","8","--arrival-max","10",
            "--io-probability","0.3","--io-min","1","--io-max","4","--disk-probability","0",
            "--pages","4","--hot-pages","2","--resources","3","--resource-probability","0.6"]
E4B_CONFIGS = [("kill","highest-pid","-"),("kill","least-cpu","-"),
               ("restart","highest-pid","on"),("restart","highest-pid","off"),
               ("restart","least-cpu","on"),("restart","least-cpu","off"),("restart","min-cost","on")]


def summarise(g):
    """Means over the runs g of one configuration (max_rollbacks_worst: the worst run)."""
    num = lambda k: [float(r[k]) for r in g if r.get(k, "") != ""]
    done = sum(int(r["finished"].split("/")[0]) for r in g); total = sum(int(r["finished"].split("/")[1]) for r in g)
    dl = sum(num("deadlocks"))
    delay = sum(float(r["avg_detection_delay"]) * float(r["deadlocks"]) for r in g) / dl if dl else 0
    lost, busy = sum(num("recovery_lost_cpu")), sum(num("cpu_busy"))
    mrb = [int(r["max_rollbacks"]) if r.get("max_rollbacks", "") != "" else 0 for r in g]
    ta = num("avg_turnaround")
    return dict(runs=len(g),
                finished_pct="%.1f" % (100.0 * done / total), ticks="%.1f" % (sum(num("ticks")) / len(g)),
                checks="%.1f" % (sum(num("deadlock_checks")) / len(g)),
                detection_cpu="%.1f" % (sum(num("detection_cpu")) / len(g)),
                deadlocks="%.2f" % (dl / len(g)), detection_delay="%.2f" % delay,
                recoveries="%.2f" % (sum(num("recoveries")) / len(g)), lost_cpu="%.1f" % (lost / len(g)),
                lost_pct="%.1f" % (100.0 * lost / busy if busy else 0),
                max_rollbacks_mean="%.2f" % (sum(mrb) / len(g)), max_rollbacks_worst=max(mrb),
                avg_turnaround="%.1f" % (sum(ta) / len(ta) if ta else 0),
                stalled=sum(1 for r in g if r["warning"]))


def e4_cost(out, quick):
    """Theme 8: how often to check when a check is not free. Same workloads as E4b."""
    seeds = range(1, 6) if quick else range(1, 31)
    intervals = [5, 20] if quick else [2, 3, 5, 10, 20, 40]
    costs = [0, 1] if quick else [0, 1, 2, 4]
    paths = {s: generate(E4B_ARGS + ["--seed", str(s)], out/"workloads"/("e4b_seed%d.txt" % s)) for s in seeds}
    rows, summary = [], []
    for cost in costs:
        for interval in intervals:
            if cost >= interval: continue      # ossim rejects it: no time would be left for processes
            g = run_all([["./ossim", rel(paths[s]), "--sched", "rr", "--quantum", "2", "--no-paging", "--max-ticks", "20000",
                          "--deadlock-every", str(interval), "--deadlock-recovery", "least-cpu",
                          "--deadlock-action", "restart", "--detect-cost", str(cost)] for s in seeds])
            for seed, row in zip(seeds, g):
                row.update(experiment="e4c", seed=seed, interval=interval, cost=cost)
            rows += g
            summary.append(dict(interval=interval, cost=cost, **summarise(g)))
    meta = ("The E4b workloads (seeds %d-%d), RR q=2, paging off, restart with least-cpu and the guard. Every check costs the kernel "
            "0/1/2/4 CPU ticks (--detect-cost); a cost that is not smaller than the interval is rejected by ossim, so those cells are absent."
            % (seeds[0], seeds[-1]))
    return rows, summary, meta


def e4_weight(out, quick):
    """Theme 8: the weight of min-cost, on workloads that no other experiment uses."""
    seeds = range(101, 106) if quick else range(101, 201)
    weights = [0, 4] if quick else [0, 1, 2, 4, 8, 16, 32]
    paths = {s: generate(E4B_ARGS + ["--seed", str(s)], out/"workloads"/("e4d_seed%d.txt" % s)) for s in seeds}
    rows, summary = [], []
    for guard in ("on", "off"):
        for policy, weight in [("least-cpu", "-")] + [("min-cost", w) for w in weights]:
            extra = (["--rollback-weight", str(weight)] if policy == "min-cost" else []) + (["--no-victim-guard"] if guard == "off" else [])
            g = run_all([["./ossim", rel(paths[s]), "--sched", "rr", "--quantum", "2", "--no-paging", "--max-ticks", "20000",
                          "--deadlock-every", "5", "--deadlock-recovery", policy, "--deadlock-action", "restart"] + extra for s in seeds])
            for seed, row in zip(seeds, g):
                row.update(experiment="e4d", seed=seed, policy=policy, weight=weight, guard=guard)
            rows += g
            summary.append(dict(policy=policy, weight=weight, guard=guard, **summarise(g)))
    meta = ("%d other workloads from the E4b generator (seeds %d-%d), RR q=2, paging off, a check every 5 ticks, restart. min-cost chooses the "
            "smallest cpu lost + weight * rollbacks. With the guard the oldest process is still never chosen; without it nothing is "
            "protected. A stalled run is unfinished after 20000 ticks: means that include one mostly measure that limit."
            % (len(seeds), seeds[0], seeds[-1]))
    return rows, summary, meta


def e4_generated(out, quick):
    """Theme 8 on generated workloads: interval x action x victim policy x guard."""
    seeds = range(1, 6) if quick else range(1, 31)
    intervals = [1, 20] if quick else [1, 2, 5, 10, 20, 40]
    cmds, keys = [], []
    for seed in seeds:
        path = generate(E4B_ARGS + ["--seed", str(seed)], out/"workloads"/("e4b_seed%d.txt" % seed))
        for interval in intervals:
            for action, policy, guard in E4B_CONFIGS:
                cmd = ["./ossim", rel(path), "--sched", "rr", "--quantum", "2", "--no-paging", "--max-ticks", "20000",
                       "--deadlock-every", str(interval), "--deadlock-recovery", policy, "--deadlock-action", action]
                if guard == "off": cmd.append("--no-victim-guard")
                cmds.append(cmd)
                keys.append(dict(experiment="e4b", seed=seed, interval=interval, action=action, policy=policy, guard=guard))
    rows = run_all(cmds)
    for row, key in zip(rows, keys): row.update(key)
    summary = []
    for interval in intervals:
        for action, policy, guard in E4B_CONFIGS:
            g = [r for r in rows if r["interval"] == interval and r["action"] == action and r["policy"] == policy and r["guard"] == guard]
            summary.append(dict(interval=interval, action=action, policy=policy, guard=guard, **summarise(g)))
    meta = ("%d generated workloads (seeds %d-%d; generator %s), RR q=2, paging off, max-ticks 20000; detection intervals %s; "
            "actions kill/restart with highest-pid/least-cpu, restart with the victim guard on and off, and restart with min-cost (default weight). "
            "checks is the number of deadlock_check() calls; lost %% is recovery_lost_cpu / cpu_busy; detection delay is weighted by the number of deadlocks; "
            "max rollbacks is the most rollbacks of one process in a run; stalled counts runs still unfinished at max-ticks."
            % (len(seeds), seeds[0], seeds[-1], " ".join(E4B_ARGS), "/".join(map(str, intervals))))
    return rows, summary, meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT_DEFAULT)); ap.add_argument("--only", help="comma-separated e1,e2,e3,e4,e5")
    ap.add_argument("--quick", action="store_true", help="small smoke grid: E1 endpoints/two schedulers, E2 selected RR cases, E3 Belady only, E4 one workload/interval; skips E5")
    ns = ap.parse_args()
    out = (ROOT / ns.out).resolve() if not Path(ns.out).is_absolute() else Path(ns.out).resolve()
    selected = set(ns.only.split(",")) if ns.only else {"e1","e2","e3","e4"} | (set() if ns.quick else {"e5"})
    invalid = selected - {"e1","e2","e3","e4","e5"}
    if invalid: ap.error("unknown experiment(s): " + ",".join(sorted(invalid)))
    # Remove only generated artifacts owned by this runner.
    owned = ["e1_scheduler_io.csv","e1_tables.md","e2_quantum.csv","e2_tables.md","e3_frames.csv","e3_tables.md","e3_belady.csv","e4_theme.csv","e4_tables.md","e4b_generated.csv","e4b_summary.csv","e4c_detect_cost.csv","e4c_summary.csv","e4d_rollback_weight.csv","e4d_summary.csv","e5_disk.csv","e5_tables.md","README.md"]
    for name in owned:
        f=out/name
        if f.exists(): f.unlink()
    out.mkdir(parents=True, exist_ok=True)
    paths = generate_specs(out, ns.quick, selected)
    docs = ["# Experiment run record", "", "Generated by `python3 tools/run_experiments.py`. All CSV measurements are parsed from simulator output. Each CSV row's `command` field is the exact simulator command used; generator arguments are captured in this harness and each generated input is retained in `workloads/`.", ""]
    all_rows = {}
    failures = []
    max_ticks = "200000"

    if "e1" in selected:
        rows=[]; scheds=["fcfs","rr"] if ns.quick else ["fcfs","rr","sjf","srtf","prio","mlfq"]
        for p in (["0.0","1.0"] if ns.quick else ["0.0","0.25","0.5","0.75","1.0"]):
            for s in scheds:
                cmd=["./ossim",rel(paths["e1_"+p]),"--sched",s,"--quantum","4","--no-paging","--max-ticks",max_ticks]
                row,output=run(cmd,allow_warning=True)
                if row["finished"] != "12/12" or row["warning"]:
                    cmd[-1]="1000000"; row,output=run(cmd,allow_warning=True)
                    if row["finished"] != "12/12" or row["warning"]:
                        raise RuntimeError("E1 did not finish after documented max-ticks retry: %s\n%s" % (" ".join(cmd),output))
                    row["retry_note"]="retried at max-ticks=1000000"
                row.update(experiment="e1",io_probability=p,scheduler=s); rows.append(row)
        save_csv(out/"e1_scheduler_io.csv",rows); all_rows["e1"]=rows
        metrics=["avg_waiting","avg_response","avg_turnaround","context_switches","throughput","utilization"]
        lines=["# E1 — Scheduler and I/O", ""]
        for m in metrics: lines += ["## "+m, "", md_table(["scheduler"]+["I/O "+p for p in sorted(set(x['io_probability'] for x in rows),key=float)], [[s]+[next(x[m] for x in rows if x['scheduler']==s and x['io_probability']==p) for p in sorted(set(x['io_probability'] for x in rows),key=float)] for s in scheds]), ""]
        (out/"e1_tables.md").write_text("\n".join(lines))
        docs += ["## E1 — Scheduler versus I/O", "", "Seed 42, 12 processes, 4 CPU bursts, burst range 2–12, arrivals 0–20, I/O range 2–8, 12 pages, hot set 3, locality 0.85, disk probability 0. Each scheduler uses quantum 4 and paging off. I/O probability: "+", ".join(["0, 1"] if ns.quick else ["0, .25, .5, .75, 1"])+". Quick runs FCFS/RR at endpoints; full runs all six schedulers at five levels. See `e1_scheduler_io.csv` and `e1_tables.md`.", ""]

    if "e2" in selected:
        rows=[]; scheds=["rr"] if ns.quick else ["rr","prio","mlfq"]; qs=[1,4] if ns.quick else range(1,9); variants=[False,True]
        for s,q,paging in itertools.product(scheds,qs,variants):
            cmd=["./ossim",rel(paths["e2"]),"--sched",s,"--quantum",str(q),"--max-ticks","200000"]
            cmd += ["--frames","8","--replace","lru"] if paging else ["--no-paging"]
            row,output=run(cmd,allow_warning=True)
            if row["finished"] != "6/6" or row["warning"]:
                if not paging: raise RuntimeError("E2 no-paging run failed to finish: %s\n%s" % (" ".join(cmd),output))
                i=cmd.index("--frames"); cmd[i+1]="12"; row,output=run(cmd,allow_warning=True)
                if row["finished"] != "6/6" or row["warning"]:
                    raise RuntimeError("E2 paging run failed with 8 and 12 frames: %s\n%s" % (" ".join(cmd),output))
                row["retry_note"]="retried with 12 frames"
            row.update(experiment="e2",scheduler=s,quantum=q,paging="on" if paging else "off"); rows.append(row)
        save_csv(out/"e2_quantum.csv",rows); all_rows["e2"]=rows
        lines=["# E2 — Quantum effect", ""]
        for paging in ["off","on"]:
            part=[r for r in rows if r['paging']==paging]
            lines += ["## Paging "+paging, "", md_table(["scheduler","quantum","context switches","response","waiting","page faults","fault rate","utilization","finished"], [[r['scheduler'],r['quantum'],r['context_switches'],r['avg_response'],r['avg_waiting'],r['page_faults'],r['fault_rate'],r['utilization'],r['finished']] for r in part]), ""]
        (out/"e2_tables.md").write_text("\n".join(lines))
        docs += ["## E2 — Quantum effect", "", "Seed 7, 6 processes, 4 bursts, burst range 2–8, arrivals 0–12, I/O probability .5/range 2–8, 8 pages, hot set 3, locality .8, no disk requests. Full grid: RR/PRIO/MLFQ, quantum 1–8, paging off and LRU with 8 frames. Quick grid: RR at q=1,4 in both variants. See `e2_quantum.csv` and `e2_tables.md`.", ""]

    if "e3" in selected:
        rows=[]; frames=[3,4] if ns.quick else [1,2,3,4,5,6,8,10,12,16]
        for repl,frame in itertools.product(["fifo","lru","clock"],frames):
            cmd=["./ossim",rel(paths["e3"]),"--sched","rr","--quantum","4","--frames",str(frame),"--replace",repl,"--max-ticks","1000000" if frame<=2 else "200000"]
            row,_=run(cmd,expect="6/6"); row.update(experiment="e3",replacer=repl,frames=frame); rows.append(row)
        save_csv(out/"e3_frames.csv",rows); all_rows["e3"]=rows
        brow=[]
        expected={("fifo",3):9,("fifo",4):10,("lru",3):10,("lru",4):8,("clock",3):9,("clock",4):10}
        for repl,frame in itertools.product(["fifo","lru","clock"],[3,4]):
            cmd=["./ossim","workloads/belady.txt","--sched","fcfs","--frames",str(frame),"--replace",repl,"--max-ticks","1000"]
            row,_=run(cmd,expect="1/1")
            if int(row["page_faults"]) != expected[(repl,frame)]: raise RuntimeError("Belady mismatch; expected %s faults, got %s: %s"%(expected[(repl,frame)],row["page_faults"]," ".join(cmd)))
            row.update(experiment="e3_belady",replacer=repl,frames=frame); brow.append(row)
        save_csv(out/"e3_belady.csv",brow)
        lines=["# E3 — Frame count and thrashing", "", "## Generated low-locality workload", "", md_table(["replacer","frames","page faults","fault rate","evictions","avg fault service","turnaround","throughput","finished"], [[r['replacer'],r['frames'],r['page_faults'],r['fault_rate'],r['evictions'],r['avg_fault_service'],r['avg_turnaround'],r['throughput'],r['finished']] for r in rows]), "", "## Belady fixture", "", md_table(["replacer","3 frames","4 frames","anomaly"], [[rp,next(r['page_faults'] for r in brow if r['replacer']==rp and r['frames']==3),next(r['page_faults'] for r in brow if r['replacer']==rp and r['frames']==4),"yes" if int(next(r['page_faults'] for r in brow if r['replacer']==rp and r['frames']==4))>int(next(r['page_faults'] for r in brow if r['replacer']==rp and r['frames']==3)) else "no"] for rp in ["fifo","lru","clock"]]), ""]
        (out/"e3_tables.md").write_text("\n".join(lines))
        docs += ["## E3 — Thrashing and Belady anomaly", "", "Generated workload: seed 99, 6 processes, 4 bursts, CPU 8–16, arrivals 0–10, I/O .3/range 2–6, 16 pages, hot set 2, locality .5, no disk. RR q=4; FIFO/LRU/Clock and the required frame grid (quick uses 3/4). Frames 1/2 use max-ticks 1,000,000. Belady fixture is `workloads/belady.txt`, 12 references from the textbook; six reported values are checked exactly. See `e3_frames.csv`, `e3_belady.csv`, `e3_tables.md`.", ""]

    if "e4" in selected:
        rows=[]; workload_names=["deadlock_three"] if ns.quick else ["deadlock_three","deadlock"]
        intervals=[1,20] if ns.quick else [1,2,5,10,20,40]
        for name in workload_names:
            workload="workloads/"+name+".txt"
            trace_cmd=["./ossim",workload,"--sched","rr","--quantum","2","--no-paging","--deadlock-every","0","--trace","--max-ticks","200"]
            _,trace=run(trace_cmd,allow_warning=True,must_unfinish=True)
            blocks=re.findall(r"\[t=\s*(\d+)\] P\d+ acquire\([^\n]*\) blocks",trace)
            if not blocks: raise RuntimeError("no blocking acquire trace line: "+" ".join(trace_cmd))
            formation=int(blocks[-1])
            for interval,policy,action in itertools.product(intervals,["none","highest-pid","least-cpu"],["kill","restart"]):
                if policy=="none" and action=="restart": continue
                cmd=["./ossim",workload,"--sched","rr","--quantum","2","--no-paging","--deadlock-every",str(interval),"--deadlock-recovery",policy,"--max-ticks","200"]
                if action=="restart": cmd+=["--deadlock-action","restart"]
                row,_=run(cmd,expect=None if policy=="none" else None,allow_warning=(policy=="none"),must_unfinish=(policy=="none"))
                # For recovery modes the workload must make progress to completion.
                if policy!="none" and action=="kill" and (row["finished"] != "2/3" or row["aborted"] != "1" or row["recoveries"] != "1"):
                    raise RuntimeError("recovery run did not produce expected 2/3 finished, one abort and one recovery: "+" ".join(cmd)+"\n"+row["command"])
                if action=="restart" and (row["finished"] != "3/3" or row["aborted"] != "0" or row["recoveries"] != "1"):
                    raise RuntimeError("restart run did not finish 3/3 after one rollback: "+row["command"])
                dt=int(row["deadlock_tick"]) if row["deadlock_tick"] else ""
                row.update(experiment="e4",workload=name,formation_tick=formation,detection_delay=(int(dt)-formation if dt!="" else ""),interval=interval,policy=policy,action=action if policy!="none" else "")
                rows.append(row)
        three=[r for r in rows if r['workload']=='deadlock_three' and r['policy'] in ('highest-pid','least-cpu') and r['action']=='kill']
        for interval in intervals:
            victims={r['policy']:r['victim'] for r in three if r['interval']==interval}
            if victims.get('highest-pid') and victims.get('least-cpu') and victims['highest-pid']==victims['least-cpu']:
                raise RuntimeError("expected victim divergence missing for deadlock_three interval %s: %r"%(interval,victims))
        save_csv(out/"e4_theme.csv",rows); all_rows["e4"]=rows
        lines=["# E4 — Deadlock detection interval and victim policy", ""]
        for name in workload_names:
            part=[r for r in rows if r['workload']==name]
            lines += ["## "+name, "", md_table(["interval","detection","delay","policy","action","victim","lost CPU","ticks","finished","aborted","recoveries","recovery lost CPU","avg turnaround"], [[r['interval'],r['deadlock_tick'],r['detection_delay'],r['policy'],r['action'],r['victim'],r['victim_lost_cpu'],r['ticks'],r['finished'],r['aborted'],r['recoveries'],r['recovery_lost_cpu'],r['avg_turnaround']] for r in part]), ""]
        brows, bsummary, bmeta = e4_generated(out, ns.quick)
        save_csv(out/"e4b_generated.csv",brows); save_csv(out/"e4b_summary.csv",bsummary); all_rows["e4b"]=brows
        lines += ["## Generated workloads (E4b)", "", bmeta, "", md_table(["interval","action","policy","guard","runs","finished %","ticks","checks","deadlocks","detection delay","recoveries","lost CPU","lost %","max rollbacks (mean)","max rollbacks (worst)","avg turnaround","stalled"], [[r[k] for k in ("interval","action","policy","guard","runs","finished_pct","ticks","checks","deadlocks","detection_delay","recoveries","lost_cpu","lost_pct","max_rollbacks_mean","max_rollbacks_worst","avg_turnaround","stalled")] for r in bsummary]), ""]
        crows, csummary, cmeta = e4_cost(out, ns.quick)
        save_csv(out/"e4c_detect_cost.csv",crows); save_csv(out/"e4c_summary.csv",csummary)
        lines += ["## Detection cost (E4c)", "", cmeta, "", md_table(["cost","interval","ticks","checks","detection CPU","deadlocks","detection delay","lost CPU","avg turnaround","stalled"], [[r[k] for k in ("cost","interval","ticks","checks","detection_cpu","deadlocks","detection_delay","lost_cpu","avg_turnaround","stalled")] for r in csummary]), ""]
        wrows, wsummary, wmeta = e4_weight(out, ns.quick)
        save_csv(out/"e4d_rollback_weight.csv",wrows); save_csv(out/"e4d_summary.csv",wsummary)
        lines += ["## Weight of a rollback in min-cost (E4d)", "", wmeta, "", md_table(["guard","policy","weight","recoveries","lost CPU","max rollbacks (mean)","max rollbacks (worst)","avg turnaround","stalled"], [[r[k] for k in ("guard","policy","weight","recoveries","lost_cpu","max_rollbacks_mean","max_rollbacks_worst","avg_turnaround","stalled")] for r in wsummary]), ""]
        (out/"e4_tables.md").write_text("\n".join(lines))
        docs += ["## E4 — Deadlock recovery", "", "Uses `workloads/deadlock_three.txt` and `workloads/deadlock.txt`, RR q=2, paging off, max-ticks 200. Formation tick is the final acquire-block trace tick from a detection-disabled run. Detection intervals are "+", ".join(map(str,intervals))+", recovery modes none/highest-pid/least-cpu, and actions kill/restart. `none` is intentionally unfinished and its WARNING is retained in parsed warning column; kill runs finish 2/3 processes and abort one victim, restart runs finish 3/3 after one rollback. Quick mode uses only three-process case and intervals 1/20. Delay is first detection tick minus formation tick. See `e4_theme.csv` and `e4_tables.md`.", "", "E4b: "+bmeta+" Per-run rows are in `e4b_generated.csv`, means per configuration in `e4b_summary.csv`.", "", "E4c: "+cmeta+" See `e4c_detect_cost.csv` and `e4c_summary.csv`.", "", "E4d: "+wmeta+" See `e4d_rollback_weight.csv` and `e4d_summary.csv`.", ""]

    if "e5" in selected:
        rows=[]
        for pattern in ["random","local","sequential"]:
            for disk,direction in itertools.product(["fcfs","sstf","scan","clook"],["up"]):
                cmd=["./ossim",rel(paths["e5_"+pattern]),"--sched","rr","--quantum","4","--frames","10","--replace","lru","--disk",disk,"--direction",direction,"--max-ticks","200000"]
                row,output=run(cmd,allow_warning=True)
                complete = row['finished'].split('/')[0] == row['finished'].split('/')[1]
                row['run_status'] = 'complete' if complete and not row['warning'] else 'warning/unfin'
                if not complete or row['warning']:
                    failures.append((cmd, output, row['finished']))
                row.update(experiment="e5",pattern=pattern,frames=10,disk_policy=disk,direction=direction); rows.append(row)
        save_csv(out/"e5_disk.csv",rows); all_rows["e5"]=rows
        lines=["# E5 — Disk request patterns (10 frames)", "", md_table(["pattern","frames","policy","movement","disk wait","fault service","faults","ticks","finished"], [[r['pattern'],r['frames'],r['disk_policy'],r['head_movement'],r['avg_disk_wait'],r['avg_fault_service'],r['page_faults'],r['ticks'],r['finished']] for r in rows]), ""]
        (out/"e5_tables.md").write_text("\n".join(lines))
        docs += ["## E5 — Disk policies", "", "Seed 123, 10 processes, 4 bursts, CPU 2–12, arrivals 0–20, I/O .2/range 2–8, 12 pages/hot set 3/locality .8, disk probability .8; random/local/sequential patterns. RR q=4, 10 LRU frames, four disk policies, direction up, max-ticks 200000. Ten frames is the smallest tested stable count for the 12-run grid. The earlier six-frame SSTF starvation results are preserved separately in `e5_disk_frames6_starvation.csv` with `e5_starvation_note.md`. See `e5_disk.csv` and `e5_tables.md`.", ""]
        if failures:
            docs += ["E5 has incomplete or warning runs; these are retained in the CSV rather than omitted. The first recorded failure is: `" + " ".join(failures[0][0]) + "` (`finished=" + failures[0][2] + "`). Full simulator output appears in `worker-b.md`.", ""]

    docs += ["## Metric definitions", "", "- `page_faults` is the absolute number of page faults.", "- `fault_rate` is `page_faults / mem_hits` in the simulator (faults per completed reference), not a conventional fraction; it can exceed 1 when a page is evicted before the faulting process retries. Prefer `page_faults` for absolute comparisons. If a table uses `fault_rate`, read it with this definition.", "- `finished=N/M` counts successful process terminations. Aborted processes are reported separately in `aborted` and do not count as successfully finished.", ""]
    (out/"README.md").write_text("\n".join(docs))
    if failures:
        cmd, output, finished = failures[0]
        raise RuntimeError("E5 run reported WARNING or did not finish (finished=%s): %s\n%s" % (finished, " ".join(cmd), output))
    print("Experiments complete:", ", ".join(sorted(selected)), "outputs:", out)

if __name__ == "__main__":
    try: main()
    except Exception as exc:
        print("run_experiments.py: "+str(exc), file=sys.stderr)
        sys.exit(1)
