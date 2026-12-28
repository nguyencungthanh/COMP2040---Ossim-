#!/bin/sh
# Hand-computed textbook and small-workload regression checks.
# A failed command is a failed test, and no unimplemented policy is skipped.
# Full per-process checks and generator integration are in regression.py.
BIN=./ossim
fail=0; pass=0; skip=0

check() {   # check <description> <command> <expected-word>
    if out=$($2 2>&1); then
        if printf '%s\n' "$out" | grep -Fq -- "$3"; then
            echo "PASS  $1"; pass=$((pass + 1))
        else
            echo "FAIL  $1"; echo "      expected: $3"; echo "$out" | sed 's/^/      /'; fail=1
        fi
    else
        echo "FAIL  $1 (command failed)"; echo "$out" | sed 's/^/      /'; fail=1
    fi
}

# --- reference policies (must pass from day one) --------------------------
check "FCFS textbook example: avg waiting 17.00" \
      "$BIN workloads/basic.txt --sched fcfs --no-paging" "avg_waiting=17.00"

check "RR q=4 textbook example: avg waiting 5.67" \
      "$BIN workloads/basic.txt --sched rr --quantum 4 --no-paging" "avg_waiting=5.67"

check "RR q=4: context switches = 4 (P1,P2,P3,P1)" \
      "$BIN workloads/basic.txt --sched rr --quantum 4 --no-paging" "context_switches=4"

check "Paging: P1 alone, FIFO, 3 frames -> 15 faults (textbook Sec. 10.4.2)" \
      "$BIN workloads/paging_p1.txt --frames 3 --replace fifo" "page_faults=15"

check "Disk: FCFS, head 53 -> 640 cylinders (textbook Sec. 11.2.1)" \
      "$BIN workloads/disk_textbook.txt --no-paging --head 53 --disk fcfs" "head_movement=640"

check "Producer/consumer completes" \
      "$BIN workloads/producer_consumer.txt --sched rr --quantum 2 --no-paging" "finished=2/2"

check "Deadlock workload without detection: A and B stall, C finishes" \
      "$BIN workloads/deadlock.txt --sched rr --quantum 2 --max-ticks 60 --no-paging" "finished=1/3"

check "Mixed workload finishes" \
      "$BIN workloads/mixed.txt --sched rr --quantum 3 --frames 6" "finished=4/4"

check "Mixed workload finishes with 1 frame (faults wait for a frame)" \
      "$BIN workloads/mixed.txt --sched rr --quantum 3 --frames 1" "finished=4/4"

# --- checkpoint 1 ----------------------------------------------------------
check "Deadlock detection reports A and B (pids 1 2)" \
      "$BIN workloads/deadlock.txt --sched rr --quantum 2 --deadlock-every 5 --max-ticks 60 --no-paging" "pids: 1 2"

for s in fcfs sjf srtf prio mlfq; do
    check "Producer/consumer completes under $s" \
          "$BIN workloads/producer_consumer.txt --sched $s --quantum 2 --no-paging" "finished=2/2"
done
# The four-process hand comparisons below check every new scheduler.
# regression.py checks arrivals.txt against tests/arrivals_hand.json as well.

# --- checkpoint 2 ----------------------------------------------------------
check "Paging: LRU, 3 frames -> 12 faults (textbook Sec. 10.4.4)" \
      "$BIN workloads/paging_p1.txt --frames 3 --replace lru" "page_faults=12"
check "Clock hand case: 3 frames, 7 faults" \
      "$BIN workloads/clock_hand.txt --frames 3 --replace clock" "page_faults=7"
check "Clock hand case under FIFO: 8 faults (Clock's second chance saves one)" \
      "$BIN workloads/clock_hand.txt --frames 3 --replace fifo" "page_faults=8"
check "Clock hand case under LRU: 8 faults" \
      "$BIN workloads/clock_hand.txt --frames 3 --replace lru" "page_faults=8"

# Textbook string with 4 frames, and Clock traced by hand in paging_p1.txt.
check "Paging: FIFO, 4 frames -> 10 faults" \
      "$BIN workloads/paging_p1.txt --frames 4 --replace fifo" "page_faults=10"
check "Paging: LRU, 4 frames -> 8 faults" \
      "$BIN workloads/paging_p1.txt --frames 4 --replace lru" "page_faults=8"
check "Paging: Clock, 3 frames -> 14 faults" \
      "$BIN workloads/paging_p1.txt --frames 3 --replace clock" "page_faults=14"
check "Paging: Clock, 4 frames -> 9 faults" \
      "$BIN workloads/paging_p1.txt --frames 4 --replace clock" "page_faults=9"

# Belady's anomaly: FIFO and Clock fault more with 4 frames than with 3;
# LRU is a stack algorithm, so a fourth frame cannot add faults.
check "Belady: FIFO, 3 frames -> 9 faults" \
      "$BIN workloads/belady.txt --frames 3 --replace fifo" "page_faults=9"
check "Belady: FIFO, 4 frames -> 10 faults (anomaly)" \
      "$BIN workloads/belady.txt --frames 4 --replace fifo" "page_faults=10"
check "Belady: LRU, 3 frames -> 10 faults" \
      "$BIN workloads/belady.txt --frames 3 --replace lru" "page_faults=10"
check "Belady: LRU, 4 frames -> 8 faults (no anomaly)" \
      "$BIN workloads/belady.txt --frames 4 --replace lru" "page_faults=8"
check "Belady: Clock, 3 frames -> 9 faults" \
      "$BIN workloads/belady.txt --frames 3 --replace clock" "page_faults=9"
check "Belady: Clock, 4 frames -> 10 faults (anomaly)" \
      "$BIN workloads/belady.txt --frames 4 --replace clock" "page_faults=10"
if ./build/mem_edges; then pass=$((pass + 4)); else fail=1; fi

check "Disk: SSTF, head 53 -> 236" \
      "$BIN workloads/disk_textbook.txt --no-paging --head 53 --disk sstf" "head_movement=236"
check "Disk: SCAN moving down, head 53 -> 236" \
      "$BIN workloads/disk_textbook.txt --no-paging --head 53 --direction down --disk scan" "head_movement=236"
check "Disk: C-LOOK moving up, head 53 -> 322" \
      "$BIN workloads/disk_textbook.txt --no-paging --head 53 --direction up --disk clook" "head_movement=322"
check "Disk: SCAN moving up, head 53 -> 331" \
      "$BIN workloads/disk_textbook.txt --no-paging --head 53 --direction up --disk scan" "head_movement=331"
check "Disk: C-LOOK moving down, head 53 -> 326" \
      "$BIN workloads/disk_textbook.txt --no-paging --head 53 --direction down --disk clook" "head_movement=326"

# Four-process handwritten CPU schedules; see workloads/scheduler_hand.txt.
check "SJF hand case W/R/T=5.50/5.50/9.25" \
      "$BIN workloads/scheduler_hand.txt --sched sjf --quantum 2 --no-paging" \
      "avg_turnaround=9.25 avg_waiting=5.50 avg_response=5.50"
check "SRTF hand case W/R/T=2.75/0.25/6.50" \
      "$BIN workloads/scheduler_hand.txt --sched srtf --quantum 2 --no-paging" \
      "avg_turnaround=6.50 avg_waiting=2.75 avg_response=0.25"
check "PRIO hand case W/R/T=5.00/3.00/8.75" \
      "$BIN workloads/scheduler_hand.txt --sched prio --quantum 2 --no-paging" \
      "avg_turnaround=8.75 avg_waiting=5.00 avg_response=3.00"
check "MLFQ hand case W/R/T=5.00/1.50/8.75" \
      "$BIN workloads/scheduler_hand.txt --sched mlfq --quantum 2 --no-paging" \
      "avg_turnaround=8.75 avg_waiting=5.00 avg_response=1.50"
check "Deadlock recovery highest pid aborts one victim" \
      "$BIN workloads/deadlock.txt --sched rr --quantum 2 --no-paging --deadlock-every 5 --deadlock-recovery highest-pid" \
      "finished=2/3 aborted=1"
check "Deadlock recovery least CPU aborts B with 4 ticks" \
      "$BIN workloads/deadlock.txt --sched rr --quantum 2 --no-paging --deadlock-every 5 --deadlock-recovery least-cpu" \
      "policy=least-cpu victim=2 lost_cpu=4"
check "Three-process cycle detection reports pids 1 2 3" \
      "$BIN workloads/deadlock_three.txt --sched rr --quantum 2 --no-paging --deadlock-every 5 --max-ticks 100" \
      "pids: 1 2 3"
check "Three-process cycle highest-pid recovery chooses pid 3 with 6 lost ticks" \
      "$BIN workloads/deadlock_three.txt --sched rr --quantum 2 --no-paging --deadlock-every 5 --deadlock-recovery highest-pid --max-ticks 100" \
      "victim=3 lost_cpu=6"
check "Three-process cycle least-cpu recovery chooses pid 1 with 5 lost ticks" \
      "$BIN workloads/deadlock_three.txt --sched rr --quantum 2 --no-paging --deadlock-every 5 --deadlock-recovery least-cpu --max-ticks 100" \
      "victim=1 lost_cpu=5"
check "Textbook recovery highest-pid chooses pid 5 with 4 lost ticks" \
      "./build/deadlock_recovery highest-pid" "victim=5 lost_cpu=4"
check "Textbook recovery least-cpu chooses pid 3 with 2 lost ticks" \
      "./build/deadlock_recovery least-cpu" "victim=3 lost_cpu=2"
check "Textbook detection safe then deadlocked vector snapshots" \
      "./build/deadlock_snapshot" "DEADLOCK t=5 pids: 2 3 4 5"
# --- theme 8: restart (total rollback) and the victim guard ----------------
fails() {   # fails <description> <command>: the command must exit with an error
    if $2 >/dev/null 2>&1; then
        echo "FAIL  $1 (command succeeded)"; fail=1
    else
        echo "PASS  $1"; pass=$((pass + 1))
    fi
}
# Hand schedule in workloads/deadlock.txt: B is rolled back at t=15 (loses 4),
# arrives again at 16 behind A, runs 18-23 alone. Finish A=18 B=24 C=15,
# waiting 8/9/9, response 0/3/2, deadlock formed at 12 (A blocks) -> delay 3.
RESTART="$BIN workloads/deadlock.txt --sched rr --quantum 2 --no-paging --deadlock-every 5 --deadlock-recovery highest-pid --deadlock-action restart"
check "Restart: B rolled back once, all 3 finish" "$RESTART" "ticks=24 finished=3/3 aborted=0"
check "Restart: hand averages T/W/R=18.67/8.67/1.67" "$RESTART" \
      "avg_turnaround=18.67 avg_waiting=8.67 avg_response=1.67"
check "Restart: B loses its 4 cpu ticks" "$RESTART" \
      "victim=2 lost_cpu=4 action=restart rollbacks=1"
check "Restart: 4 checks, 1 deadlock, detected 3 ticks after it formed" "$RESTART" \
      "deadlock_checks=4 deadlocks=1 avg_detection_delay=3.00"
for p in highest-pid least-cpu; do
    for g in on off; do
        check "Textbook restart $p, guard $g (deadlock_restart.c)" \
              "./build/deadlock_restart $p $g" "PASS deadlock_restart $p guard=$g"
    done
done
GUARD="$BIN workloads/deadlock_guard.txt --sched rr --quantum 2 --no-paging --deadlock-every 1 --deadlock-recovery highest-pid --deadlock-action restart"
check "Guard: second rollback goes to B, not C again" "$GUARD" \
      "RECOVERY t=19 policy=highest-pid victim=2 lost_cpu=7 action=restart rollbacks=1"
check "Guard: no process rolled back twice" "$GUARD" "rollbacks=2 max_rollbacks=1 victim_guard=on"
check "No guard: C rolled back both times" "$GUARD --no-victim-guard" \
      "RECOVERY t=19 policy=highest-pid victim=3 lost_cpu=3 action=restart rollbacks=2"
check "Kill is still the default action" \
      "$BIN workloads/deadlock.txt --sched rr --quantum 2 --no-paging --deadlock-every 5 --deadlock-recovery highest-pid --deadlock-action kill" \
      "finished=2/3 aborted=1"
fails "--deadlock-action must be kill or restart" "$BIN workloads/deadlock.txt --deadlock-every 5 --deadlock-recovery highest-pid --deadlock-action bad"
fails "--deadlock-action restart needs a victim policy" "$BIN workloads/deadlock.txt --deadlock-every 5 --deadlock-action restart"
fails "--no-victim-guard needs restart" "$BIN workloads/deadlock.txt --deadlock-every 5 --deadlock-recovery highest-pid --no-victim-guard"

# --- min-cost victim: cost = cpu since the last start + weight * rollbacks ---
# deadlock_guard.txt again. t=8: B and C have both run 3 ticks and A is the
# oldest, so the largest pid C is rolled back. t=19: B has run 7 and was never
# rolled back, cost 7; C has run 3 and was rolled back once, cost 3 + weight.
# Weight 4 is a tie (largest pid: C), weight 5 makes B the cheaper victim.
MINCOST="$BIN workloads/deadlock_guard.txt --sched rr --quantum 2 --no-paging --deadlock-every 1 --deadlock-recovery min-cost --deadlock-action restart"
check "Min-cost: equal cost, largest pid C is rolled back" "$MINCOST --rollback-weight 4" \
      "RECOVERY t=19 policy=min-cost victim=3 lost_cpu=3 action=restart rollbacks=2"
check "Min-cost: weight 5 spares C, B is rolled back" "$MINCOST --rollback-weight 5" \
      "RECOVERY t=19 policy=min-cost victim=2 lost_cpu=7 action=restart rollbacks=1"
check "Min-cost: the default weight is 4" "$MINCOST" "victim=3 lost_cpu=3 action=restart rollbacks=2"
check "Min-cost with kill chooses like least-cpu" \
      "$BIN workloads/deadlock_three.txt --sched rr --quantum 2 --no-paging --deadlock-every 5 --deadlock-recovery min-cost" \
      "policy=min-cost victim=1 lost_cpu=5"
fails "--rollback-weight must be nonnegative" "$MINCOST --rollback-weight -1"
fails "--rollback-weight needs min-cost" "$RESTART --rollback-weight 4"

# --- detection cost ---------------------------------------------------------
# Same run as RESTART, but each check costs 2 ticks (D). By hand:
#   0-1 A, 2-3 C, 4-5 B, D 6-7, 8-9 A, 10 C, D 11-12, 13 C, 14-15 B (blocks on
#   R1), D 16-17, 18 A (blocks on R2: deadlock), 19-20 C, check at 20 restarts
#   B, D 21-22, 23-24 A, 25 B, D 26-27, 28-30 B, D 31-32, 33-34 B.
# Finish A=25 B=35 C=21, waiting 16/13/13, 6 checks * 2 ticks = 12, delay 2.
check "Detection cost: hand schedule, D ticks between the bursts" "$RESTART --detect-cost 2 --gantt" \
      "[18-18] P1 | [19-20] P3 | [21-22] D | [23-24] P1 | [25-25] P2 | [26-27] D | [28-30] P2 | [31-32] D | [33-34] P2"
check "Detection cost: hand averages T/W/R=26.67/14.00/1.67" "$RESTART --detect-cost 2" \
      "avg_turnaround=26.67 avg_waiting=14.00 avg_response=1.67"
check "Detection cost: 6 checks use 12 ticks" "$RESTART --detect-cost 2" \
      "deadlock_checks=6 deadlocks=1 avg_detection_delay=2.00 detection_cpu=12"
check "Detection cost 0 is the default" "$RESTART --detect-cost 0" "ticks=24 finished=3/3 aborted=0"
fails "--detect-cost must be smaller than the interval" "$RESTART --detect-cost 5"
fails "--detect-cost must be nonnegative" "$RESTART --detect-cost -1"
fails "--detect-cost needs --deadlock-every" "$BIN workloads/deadlock.txt --detect-cost 1"

if ./build/policy_edges; then pass=$((pass + 7)); else fail=1; fi
if python3 tests/regression.py; then pass=$((pass + 1)); else fail=1; fi

echo "---"
echo "$pass passed, $skip skipped, $([ $fail = 0 ] && echo 0 || echo some) failed"
exit $fail
