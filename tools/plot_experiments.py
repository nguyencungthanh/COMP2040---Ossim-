#!/usr/bin/env python3
"""Draw the experiment figures from the CSV files of tools/run_experiments.py.

    python3 tools/run_experiments.py
    python3 tools/plot_experiments.py          # or: make plots

Every value is read from a CSV; nothing is typed in here. Each figure is
written as PNG (slides) and PDF (report) to <in>/figures. A figure whose CSV
is missing is skipped with a message. This is the only tool that needs
matplotlib; the simulator, the tests and the experiments do not.
"""
import argparse
import csv
import sys
from pathlib import Path

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except ImportError:
    sys.exit("plot_experiments.py needs matplotlib: python3 -m pip install matplotlib")

ROOT = Path(__file__).resolve().parent.parent
# Colour-blind safe categorical order; a policy keeps its colour in a figure.
BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
INK, INK2, GRID, MUTED = "#191919", "#666666", "#e3e3e3", "#c9c9c9"
MARKERS = ["o", "s", "^", "D"]

plt.rcParams.update({
    "font.family": "sans-serif", "font.size": 11, "text.color": INK,
    "axes.edgecolor": MUTED, "axes.labelcolor": INK2, "axes.titlesize": 12,
    "axes.titlelocation": "left", "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "xtick.color": INK2, "ytick.color": INK2, "legend.frameon": False,
    "axes.ymargin": 0.12, "lines.linewidth": 2, "lines.markersize": 7, "savefig.dpi": 200, "pdf.fonttype": 42,
})


def read(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def pick(rows, **want):
    return [r for r in rows if all(r[k] == v for k, v in want.items())]


def num(row, key):
    return float(row[key].rstrip("%"))


def line(ax, rows, x, y, label, i, colour, **kw):
    rows = sorted(rows, key=lambda r: num(r, x))
    ax.plot([num(r, x) for r in rows], [num(r, y) for r in rows], color=colour, label=label,
            marker=MARKERS[i % 4], markeredgecolor="white", clip_on=False, **kw)


def bars(ax, groups, series, value, colours):
    """Grouped bars: value(group, series) gives the height, printed on the cap."""
    width = min(0.8 / len(series), 0.34)
    for i, s in enumerate(series):
        xs = [g + (i - (len(series) - 1) / 2) * width for g in range(len(groups))]
        b = ax.bar(xs, [value(g, s) for g in groups], width * 0.92, color=colours[i], label=s)
        ax.bar_label(b, fmt=lambda v: f"{v:,.0f}", padding=2, fontsize=8, color=INK2)
    ax.set_xticks(range(len(groups)), groups)
    ax.grid(axis="x", visible=False)


def finish(fig, title, note, handles=None, ncol=4):
    """Title and setup on top, one shared legend below them."""
    h = fig.get_figheight()
    fig.suptitle(title, x=0.01, y=1 - 0.10 / h, ha="left", va="top", fontsize=14, fontweight="bold")
    fig.text(0.01, 1 - 0.42 / h, note, ha="left", va="top", fontsize=10, color=INK2)
    top = 0.62
    if handles:
        fig.legend(*handles, loc="upper left", bbox_to_anchor=(0.0, 1 - 0.66 / h), ncol=ncol, handlelength=2.8)
        top = 0.92
    fig.tight_layout(rect=(0, 0, 1, 1 - top / h))
    return fig


def interval_axis(ax, rows):
    ticks = sorted({int(r["interval"]) for r in rows})
    ax.set_xscale("log", base=2)
    ax.set_xticks(ticks, [str(t) for t in ticks])
    ax.minorticks_off()
    ax.set_xlabel("ticks between deadlock checks")
    ax.set_ylim(bottom=0)


def fig_e1(d):
    rows = read(d / "e1_scheduler_io.csv")
    scheds = list(dict.fromkeys(r["scheduler"] for r in rows))
    metrics = [("avg_waiting", "avg waiting (ticks)"), ("avg_response", "avg response (ticks)")]
    fig, axes = plt.subplots(2, len(scheds), figsize=(12, 5.6), sharex=True, sharey="row", squeeze=False)
    for ax_row, (m, label) in zip(axes, metrics):
        for ax, s in zip(ax_row, scheds):
            for other in scheds:
                line(ax, pick(rows, scheduler=other), "io_probability", m, None, 0, MUTED,
                     linewidth=1, markersize=0, zorder=1)
            line(ax, pick(rows, scheduler=s), "io_probability", m, s, 0, BLUE, zorder=3)
            ax.set_ylim(bottom=0)
            ax.set_xticks([0, 0.5, 1], ["0", "0.5", "1"])
        ax_row[0].set_ylabel(label)
    for ax, s in zip(axes[0], scheds):
        ax.set_title(s.upper(), fontweight="bold")
    for ax in axes[1]:
        ax.set_xlabel("I/O probability")
    return finish(fig, "E1  Scheduler and I/O",
                  "Blue: the scheduler named above. Grey: the others. 12 processes, q=4, paging off, one seed.")


def fig_e2(d):
    rows = pick(read(d / "e2_quantum.csv"), paging="off")
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.4))
    for ax, (m, title) in zip(axes, [("context_switches", "Context switches"),
                                     ("avg_response", "Avg response (ticks)"),
                                     ("avg_waiting", "Avg waiting (ticks)")]):
        for i, (s, c) in enumerate(zip(["rr", "prio", "mlfq"], [BLUE, ORANGE, AQUA])):
            part = pick(rows, scheduler=s)
            if part:
                line(ax, part, "quantum", m, s.upper(), i, c)
        ax.set_title(title)
        ax.set_xlabel("quantum q (ticks)")
        ax.set_ylim(bottom=0)
    return finish(fig, "E2  Effect of the quantum", "6 processes, paging off, one seed. A context switch itself costs no ticks in ossim.",
                  axes[0].get_legend_handles_labels())


def fig_e3(d):
    rows, belady = read(d / "e3_frames.csv"), read(d / "e3_belady.csv")
    names, colours = ["fifo", "lru", "clock"], [BLUE, ORANGE, AQUA]
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.4))
    for ax, (m, title) in zip(axes, [("page_faults", "Page faults, 6 processes"),
                                     ("utilization", "CPU utilization (%), same runs")]):
        for i, (n, c) in enumerate(zip(names, colours)):
            line(ax, pick(rows, replacer=n), "frames", m, n.upper(), i, c)
        ax.set_title(title)
        ax.set_xlabel("frames")
        ax.set_xticks(range(0, 17, 4))
        ax.set_ylim(bottom=0)
    bars(axes[2], ["3 frames", "4 frames"], names,
         lambda g, s: num(pick(belady, replacer=s, frames=g[0])[0], "page_faults"), colours)
    axes[2].set_title("Page faults, belady.txt")
    return finish(fig, "E3  Frames, thrashing and Belady's anomaly",
                  "Left and middle: generated low-locality workload, RR q=4. Right: textbook reference string, one process.",
                  axes[0].get_legend_handles_labels())


def fig_e4(d):
    rows = pick(read(d / "e4b_summary.csv"), action="restart")
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.6))
    for ax, (m, title) in zip(axes, [("lost_cpu", "CPU ticks lost per run"),
                                     ("max_rollbacks_worst", "Most rollbacks of one process"),
                                     ("avg_turnaround", "Avg turnaround (ticks)")]):
        for i, (policy, c) in enumerate([("highest-pid", BLUE), ("least-cpu", ORANGE)]):
            for guard, style in [("on", "-"), ("off", "--")]:
                line(ax, pick(rows, policy=policy, guard=guard), "interval", m,
                     f"{policy}, guard {guard}", i, c, linestyle=style)
        line(ax, pick(rows, policy="min-cost", guard="on"), "interval", m, "min-cost, guard on", 2, AQUA)
        ax.set_title(title)
        interval_axis(ax, rows)
    return finish(fig, "E4  Restart recovery: victim policy and guard",
                  "Means over %s generated workloads (middle: worst run). 8 processes, 3 resources, RR q=2, paging off." % rows[0]["runs"],
                  axes[0].get_legend_handles_labels(), ncol=5)


def fig_e4c(d):
    rows = read(d / "e4c_summary.csv")
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.6))
    ramp = ["#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]      # ordered: a darker blue is a higher cost
    for ax, (m, title) in zip(axes, [("avg_turnaround", "Avg turnaround (ticks), ring = best interval"),
                                     ("detection_cpu", "CPU ticks spent on checks"),
                                     ("detection_delay", "Ticks from deadlock to detection")]):
        for i, cost in enumerate(sorted({r["cost"] for r in rows}, key=int)):
            part = pick(rows, cost=cost)
            line(ax, part, "interval", m, f"{cost} ticks per check", i, ramp[i % 4])
            if m == "avg_turnaround":
                best = min(part, key=lambda r: num(r, m))
                ax.plot(num(best, "interval"), num(best, m), "o", markersize=15, markerfacecolor="none",
                        markeredgecolor=INK, markeredgewidth=1.5)
        ax.set_title(title)
        interval_axis(ax, rows)
    return finish(fig, "E4c  How often to check when a check is not free",
                  "Means over %s generated workloads. Restart with least-cpu and the guard, RR q=2, paging off." % rows[0]["runs"],
                  axes[0].get_legend_handles_labels())


def fig_e4d(d):
    rows = read(d / "e4d_summary.csv")
    mc = pick(rows, policy="min-cost")
    weights = sorted({int(r["weight"]) for r in mc})
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.6))
    for ax, (m, title) in zip(axes, [("lost_cpu", "CPU ticks lost per run"),
                                     ("max_rollbacks_mean", "Most rollbacks of one process, mean"),
                                     ("stalled", "Runs that never finish, of %s" % mc[0]["runs"])]):
        for guard, c, i in [("on", AQUA, 2), ("off", ORANGE, 1)]:
            if guard == "off" and m != "stalled":
                continue                    # its means are set by max-ticks once a run stalls
            part = {int(r["weight"]): num(r, m) for r in pick(mc, guard=guard)}
            ax.plot(range(len(weights)), [part[w] for w in weights], color=c, marker=MARKERS[i], clip_on=False,
                    markeredgecolor="white", label=f"min-cost, guard {guard}")
        if m != "stalled":
            base = {g: num(pick(rows, policy="least-cpu", guard=g)[0], m) for g in ("on", "off")}
            for guard, v in base.items():       # the label sits outside the band between the two
                va, dy = ("bottom", 3) if v == max(base.values()) else ("top", -4)
                ax.axhline(v, color=INK2, linewidth=1.5, linestyle=(0, (4, 3)), zorder=1)
                ax.annotate(f"least-cpu, guard {guard}: {v:g}", (0, v), xytext=(0, dy), textcoords="offset points",
                            fontsize=9, color=INK2, va=va)
        ax.set_title(title)
        ax.set_xticks(range(len(weights)), weights)
        ax.set_xlabel("weight of one rollback (ticks)")
        ax.set_ylim(0, ax.get_ylim()[1] * 1.08)
    return finish(fig, "E4d  Putting the number of rollbacks in the victim's cost",
                  "%s generated workloads, a check every 5 ticks, RR q=2, paging off. Guard on: the oldest process is never a victim." % mc[0]["runs"],
                  axes[2].get_legend_handles_labels())


def fig_e5(d):
    rows = read(d / "e5_disk.csv")
    patterns = list(dict.fromkeys(r["pattern"] for r in rows))
    policies = ["fcfs", "sstf", "scan", "clook"]
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.6))
    for ax, (m, title) in zip(axes, [("head_movement", "Head movement (cylinders)"),
                                     ("avg_disk_wait", "Avg wait in the disk queue (ticks)")]):
        bars(ax, patterns, policies, lambda g, s: num(pick(rows, pattern=g, disk_policy=s)[0], m),
             [BLUE, ORANGE, AQUA, YELLOW])
        ax.set_title(title)
        ax.set_xlabel("pattern of the disk requests")
    h, l = axes[0].get_legend_handles_labels()
    return finish(fig, "E5  Disk scheduling",
                  "10 processes, RR q=4, 10 LRU frames, one seed per pattern. Page-ins share the disk with file I/O.",
                  (h, [x.upper().replace("CLOOK", "C-LOOK") for x in l]))


FIGURES = {
    "e1_scheduler_io": fig_e1, "e2_quantum": fig_e2, "e3_frames": fig_e3,
    "e4_victim_policy": fig_e4, "e4c_detect_cost": fig_e4c, "e4d_rollback_weight": fig_e4d,
    "e5_disk": fig_e5,
}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="src", default="reports/experiments", help="directory with the experiment CSV files")
    ns = ap.parse_args()
    src = Path(ns.src) if Path(ns.src).is_absolute() else ROOT / ns.src
    out, drawn = src / "figures", 0
    for name, draw in FIGURES.items():
        try:
            fig = draw(src)
        except FileNotFoundError as e:
            print(f"skip {name}: {Path(e.filename).name} not found")
            continue
        out.mkdir(exist_ok=True)
        for ext in ("png", "pdf"):
            fig.savefig(out / f"{name}.{ext}")
        plt.close(fig)
        drawn += 1
        print(f"wrote {out / name}.png and .pdf")
    if not drawn:
        sys.exit("no CSV files in %s; run tools/run_experiments.py first" % src)


if __name__ == "__main__":
    main()
