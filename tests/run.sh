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

check "Disk: busy SCAN, service 80/95/55 -> 293 cylinders" \
      "$BIN workloads/disk_busy.txt --no-paging --head 50 --direction up --disk scan" \
      "head_movement=293"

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
if ./build/policy_edges; then pass=$((pass + 7)); else fail=1; fi
if python3 tests/regression.py; then pass=$((pass + 2)); else fail=1; fi

echo "---"
echo "$pass passed, $skip skipped, $([ $fail = 0 ] && echo 0 || echo some) failed"
exit $fail
