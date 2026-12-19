# ossim - COMP2040 kernel simulator

A C99, tick-based simulator combining six CPU schedulers, demand paging,
a single disk, semaphores, multi-instance resources, deadlock detection and
optional deadlock recovery. The implementation covers Checkpoints 1 and 2 and
theme 8 (deadlock recovery); final experiments and the report are in progress.

## Build and verify

```sh
make
make test
./ossim --help
./ossim workloads/arrivals.txt --sched srtf --no-paging --gantt
```

The simulator requires only a C99 compiler and the C standard library. The
regression suite and workload generator also use Python 3 (standard library
only). Build flags are `-std=c99 -Wall -Wextra -Werror -O2 -g`.
`make test` must finish with zero failed/skipped checks. It checks hand-derived
scheduler metrics, the textbook paging/disk cases, resource-vector snapshots,
policy boundaries, producer/consumer integration and generator validation.
`tests/arrivals_hand.json` records the independent six-process hand schedules
used in progress report 1. `tests/regression.py` checks the exact Gantt schedules,
all 36 per-process results and the reported waiting/response/turnaround averages.

`--trace` prints state changes, `--gantt` prints an inclusive-tick CPU timeline,
and `--csv out.csv` writes per-process metrics. A timeline `[0-3]` means four
CPU ticks and completion at time 4. For hand scheduler comparisons use
`--no-paging`. A process unfinished at `--max-ticks` prints a warning; check
`finished=N/N` when running experiments, since a time limit is not a CLI error.

## Implemented policies and deterministic conventions

* **FCFS:** one FIFO, non-preemptive (provided reference policy).
* **RR:** one FIFO, `--quantum q`; renews a turn when no competitor is ready.
* **SJF:** one ready FIFO with stable minimum-current-burst selection; no
  preemption. Burst lengths are known exactly in the simulator.
* **SRTF:** the same selection, preempting only for a strictly shorter current
  remaining burst. Equal remaining lengths keep the running process.
* **PRIO:** stable minimum-priority selection, lower number first; strict higher
  priority preempts, and equal priorities rotate after q CPU ticks. A dispatch
  starts a fresh turn, including after higher-priority preemption. A lower
  priority does not force a quantum switch.
* **MLFQ:** three FIFOs at q, 2q and 4q. Exhausting an allotment demotes
  immediately (including a burst that then blocks); early blocking retains the
  level and resets the turn on waking. Higher-level preemption retains the
  unused allotment and inserts at the same-level tail. At times 20,40,... all
  PCBs, including blocked ones, reset to level 0 and a fresh allotment. Existing
  ready queues merge in old level order 0,1,2, preserving each FIFO. If a process
  is running it follows existing ready processes. The per-tick hook performs
  boosts even while the CPU is idle. Only successful CPU ticks consume an
  allotment; a page-fault handling tick does not.
* **Paging:** FIFO (provided), LRU by `last_used`, and second-chance Clock with
  a persistent hand initially at frame 0. Loading frames cannot be victims;
  LRU timestamp ties use the smaller frame index. Clock advances past a victim.
* **Disk:** FCFS (provided), SSTF, SCAN with an edge waypoint before reversal,
  and C-LOOK with real movement counted during wrapping. Equal choices retain
  request submission order. Both up/down directions work. C-LOOK does not visit
  disk edges merely to wrap.

Arrivals and I/O events are delivered before preemption. All queue ties above
therefore inherit the starter event creation order. The first dispatch counts
as one context switch; redispatching the same pid does not add another one.

## Detection and the recovery theme

```sh
./ossim workloads/deadlock.txt --sched rr --quantum 2 --no-paging \
  --deadlock-every 5 --max-ticks 60
./ossim workloads/deadlock.txt --sched rr --quantum 2 --no-paging \
  --deadlock-every 5 --deadlock-recovery highest-pid --gantt
./ossim workloads/deadlock.txt --sched rr --quantum 2 --no-paging \
  --deadlock-every 5 --deadlock-recovery least-cpu --gantt
```

The detector uses textbook multi-instance `Work`, `Allocation`, `Request` and
`Finish` reduction. It reports resource holders that cannot finish, with pids
in increasing order, once per unchanged set. `--deadlock-every 0` disables it.
The theme is Guide Section 6 option 8, deadlock recovery. The optional
`--deadlock-recovery` policies are `none` (default), `highest-pid`, and
`least-cpu` (least executed CPU work, highest pid on ties). Recovery requires a
positive detection interval. A victim is removed with `kernel_abort`; its
resources are released and all resource FIFO heads are reconsidered, even
resources it did not hold. The detector repeats reduction after each abort, so
several independent cycles may require several victims. `recoveries` and
`recovery_lost_cpu` report the number aborted and their executed CPU ticks.
A killed process is counted as aborted, not successfully finished.

The textbook simultaneous resource-vector example is tested directly in
`tests/deadlock_snapshot.c`, because the workload syntax acquires one resource
at a time. Run `./build/deadlock_snapshot` after `make test`. Its textbook
processes P0..P4 correspond to simulator pids 1..5. The initial state is reducible;
changing P2's C request from 0 to 1 leaves simulator pids 2,3,4,5 deadlocked.

### Theme 8 validation

The three-process cycle gives the two victim policies different outcomes:

```sh
./ossim workloads/deadlock_three.txt --sched rr --quantum 2 --no-paging \
  --deadlock-every 5 --deadlock-recovery highest-pid --max-ticks 100
./ossim workloads/deadlock_three.txt --sched rr --quantum 2 --no-paging \
  --deadlock-every 5 --deadlock-recovery least-cpu --max-ticks 100
```

The first reports `victim=3 lost_cpu=6`; the second reports
`victim=1 lost_cpu=5`. `tests/deadlock_recovery.c` applies the real
`kernel_abort()` path to the textbook vector and checks `highest-pid` selecting
pid 5 with 4 lost ticks and `least-cpu` selecting pid 3 with 2 lost ticks.

The resource detector assumes processes that can finish eventually release
their allocations, as in the textbook algorithm. Resource ownership is not
tracked for semaphores; arbitrary semaphore-only or mixed semaphore/resource
cycles are not diagnosed. FIFO admission can impose dependencies beyond the
textbook resource-vector model. Workloads must explicitly release resources
they acquire; normal termination does not automatically release them.

### Restart (total rollback) and the victim guard

`--deadlock-action kill|restart` chooses what recovery does to the victim;
`kill` is the default, so runs without the option are unchanged. `restart`
calls `kernel_restart()`: the victim leaves every waiting list, gives back what
it holds, loses its frames, and arrives again at the next tick to run all of
its operations from the beginning. It keeps its arrival time, so its
turnaround includes the lost runs; the CPU it had used since its last start is
added to `recovery_lost_cpu`, and `least-cpu` compares only that work.

With restart a deadlock can form again with the same processes, so the
victim choice has a guard (on by default, `--no-victim-guard` turns it off for
experiments):

1. The candidate that arrived first (lowest pid on ties) is never chosen while
   there is another one. The oldest unfinished process therefore never rolls
   back and always progresses, so the system cannot livelock and no process is
   restarted forever.
2. Among the others, fewer rollbacks come first; the policy breaks ties.

Rule 2 alone is not enough with total rollback: two processes that meet in
every round then restart each other in turn and neither finishes (this was
observed before rule 1 was added). Restart repeats semaphore operations a
victim already did, so it is meant for resource-only critical sections.

```sh
./ossim workloads/deadlock.txt --sched rr --quantum 2 --no-paging \
  --deadlock-every 5 --deadlock-recovery highest-pid --deadlock-action restart --gantt
./ossim workloads/deadlock_guard.txt --sched rr --quantum 2 --no-paging \
  --deadlock-every 1 --deadlock-recovery highest-pid --deadlock-action restart
./ossim workloads/deadlock_guard.txt --sched rr --quantum 2 --no-paging \
  --deadlock-every 1 --deadlock-recovery highest-pid --deadlock-action restart \
  --no-victim-guard
```

Hand checks in `make test`: on `deadlock.txt`, B is rolled back at t=15 (4 lost
ticks), arrives again at 16 behind A and runs 18-23, giving finish times
A=18, B=24, C=15 and averages T/W/R = 18.67/8.67/1.67. On
`deadlock_guard.txt` the cycle {1,2,3} forms at t=8 and t=19; C is rolled back
first, and at t=19 the guard picks B (C already has a rollback) while
`--no-victim-guard` picks C again. `tests/deadlock_restart.c` runs the textbook
Section 8.6.2 vector twice with the real `kernel_restart()`: highest-pid
restarts pid 5 then pid 4 with the guard (pid 5 twice without), least-cpu
restarts pid 3 then pid 5 (pid 3 twice without).

With detection on, the summary adds `deadlock_checks`, `deadlocks` (reports)
and `avg_detection_delay`: the detection tick minus the tick the deadlock
formed, which is when the last member of the set blocked. With restart it
also adds `rollbacks`, `max_rollbacks` (most for one process) and the guard.

## Reproducible workload generator

```sh
python3 tools/generate_workload.py --seed 42 --processes 8 --bursts 4 \
  --burst-min 2 --burst-max 12 --arrival-max 20 \
  --io-probability 0.5 --io-min 2 --io-max 8 \
  --pages 12 --hot-pages 3 --locality 0.85 \
  --disk-probability 0.4 --disk-pattern local --disk-local-radius 10 \
  --output workloads/generated.txt
./ossim workloads/generated.txt --sched mlfq --quantum 2 --replace clock \
  --frames 12 --disk sstf
```

For theme 8, `--resources N` (2..32, default 0 = none) declares single-type
resources R1..RN with `--resource-instances` each, and with
`--resource-probability` a CPU burst runs while holding two random resources,
taken in random order (acquire Rx, first half, acquire Ry, second half, release
both), so deadlocks can form. Without `--resources` the output is unchanged.

Use `--disk-pattern random|local|sequential`; cylinders default to 200. Disk
requests and I/O occur between CPU bursts. Locality is the probability of drawing
from a per-process hot set; the remaining references draw from all virtual pages,
so a cold draw may also land in the hot set. Use `--output -` (default) for stdout.
Every option is validated against simulator limits. Identical arguments and seed
produce identical workload text. Changing parameters can change later random
draws, so preserve generated files and use matched seeds for comparisons.

## Repository contents

- `src/` and `include/`: simulator implementation and interfaces.
- `tests/`: shell, Python and C checks, including textbook deadlock detection,
  kill and restart recovery checks, plus the hand-derived scheduling fixture.
- `workloads/`: input fixtures required to run and test the simulator.
- `tools/generate_workload.py`: seeded workload generator used by the tests.
- `tools/run_experiments.py`: reproducible experiment grids and CSV/table
  output; results are kept outside version control under `reports/experiments/`.
  E4 runs the recovery fixtures with kill and restart, and E4b 30 generated
  resource workloads over detection interval, action, victim policy and guard.
- `tools/validate_integration.py`: optional mixed-policy integration checks.
- `Makefile`: build and test commands; `.gitignore`: source-only tracking rules.

Run commands from the repository root. The GitHub repository contains the code,
tests and files needed to build and run them. Reports, PDFs, LaTeX sources,
experiment output, archives, compiled binaries and temporary files are kept
outside version control. Progress report 1 is submitted separately.
