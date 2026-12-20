#!/usr/bin/env python3
"""Assertions on complete results, command errors and seeded generation."""
import csv
import json
import re
import subprocess
import tempfile
from pathlib import Path


def run(*args):
    return subprocess.run(args, text=True, capture_output=True, check=True).stdout


# All values below come from handwritten Gantt schedules, not another
# implementation. Rows are (first run, finish, waiting), in pid order.
hand = {
    'fcfs': [(0,8,0), (8,12,7), (12,14,10), (14,15,11)],
    'rr': [(0,15,7), (2,11,6), (4,6,2), (8,9,5)],
    'sjf': [(0,8,0), (11,15,10), (9,11,7), (8,9,5)],
    'srtf': [(0,15,7), (1,8,3), (2,4,0), (4,5,1)],
    'prio': [(0,14,6), (1,7,2), (3,5,1), (14,15,11)],
    'mlfq': [(0,15,7), (2,13,8), (4,6,2), (6,7,3)],
}
with tempfile.TemporaryDirectory(prefix='ossim-tests-') as tmp:
    tmp = Path(tmp)
    for policy, expected in hand.items():
        path = tmp / f'{policy}.csv'
        out = run('./ossim', 'workloads/scheduler_hand.txt', '--sched', policy,
                  '--quantum', '2', '--no-paging', '--csv', str(path))
        rows = list(csv.DictReader(path.open()))
        got = [tuple(int(row[k]) for k in ('first_run', 'finish', 'waiting')) for row in rows]
        assert got == expected, (policy, got, expected)
        for row in rows:
            assert int(row['turnaround']) == int(row['cpu_time']) + int(row['waiting'])
            assert int(row['response']) == int(row['first_run']) - int(row['arrival'])

    # Check the exact six-process schedules and all 36 rows used in report 1.
    # The expected intervals are independently hand-derived test fixtures.
    arrivals_hand = json.loads(Path('tests/arrivals_hand.json').read_text())
    for policy, schedule in arrivals_hand['schedules'].items():
        path = tmp / f'arrivals_{policy}.csv'
        out = run('./ossim', arrivals_hand['workload'], '--sched', policy,
                  '--quantum', str(arrivals_hand['quantum']), '--no-paging',
                  '--gantt', '--csv', str(path))
        rows = list(csv.DictReader(path.open()))
        assert len(rows) == len(arrivals_hand['arrivals']), policy
        totals = [0, 0, 0]
        for index, row in enumerate(rows):
            pid = index + 1
            arrival = arrivals_hand['arrivals'][index]
            cpu = arrivals_hand['cpu'][index]
            io = arrivals_hand['io'][index]
            spans = [(start, end) for start, end, chosen in schedule if chosen == pid]
            assert sum(end - start for start, end in spans) == cpu, (policy, pid)
            first, finish = spans[0][0], spans[-1][1]
            expected = dict(pid=pid, arrival=arrival, first_run=first, finish=finish,
                            waiting=finish-arrival-cpu-io, response=first-arrival,
                            turnaround=finish-arrival)
            for key, value in expected.items():
                assert int(row[key]) == value, (policy, pid, key, row[key], value)
            for metric, key in enumerate(('waiting', 'response', 'turnaround')):
                totals[metric] += expected[key]
        for metric, total in zip(('waiting', 'response', 'turnaround'), totals):
            assert f'avg_{metric}={total / len(rows):.2f}' in out, (policy, metric)
        actual_schedule = [(int(start), int(end) + 1,
                            0 if chosen == 'idle' else int(chosen[1:]))
                           for start, end, chosen in
                           re.findall(r'\[(\d+)-(\d+)\] (P\d+|idle)', out)]
        assert actual_schedule == [tuple(span) for span in schedule], policy
    generator = ['python3', 'gen/generate_workload.py',
                 '--processes', '3', '--bursts', '3', '--burst-min', '2',
                 '--burst-max', '4', '--pages', '4', '--hot-pages', '2',
                 '--arrival-max', '5', '--disk-probability', '1']
    patterns = ('random', 'local', 'sequential')
    for pattern in patterns:
        args = generator + ['--seed', '73', '--disk-pattern', pattern]
        first = run(*args)
        assert first == run(*args), 'generator reproducibility'
        path = tmp / f'generated_{pattern}.txt'
        path.write_text(first)
        for disk in ('fcfs', 'sstf', 'scan', 'clook'):
            out = run('./ossim', str(path), '--sched', 'mlfq', '--quantum', '2',
                      '--frames', '5', '--replace', 'clock', '--disk', disk)
            assert 'finished=3/3' in out and 'WARNING' not in out
    seed_input = tmp / 'generated_seed.txt'
    for seed in range(100):
        pattern = patterns[seed % len(patterns)]
        args = generator + ['--seed', str(seed), '--disk-pattern', pattern]
        workload = run(*args)
        assert workload == run(*args), (seed, pattern, 'generator reproducibility')
        seed_input.write_text(workload, encoding='ascii')
        out = run('./ossim', str(seed_input), '--sched', 'mlfq', '--quantum', '2',
                  '--frames', '5', '--replace', 'clock', '--disk', 'scan')
        assert 'finished=3/3' in out and 'WARNING' not in out, (seed, pattern)
    print('PASS  generator: 100 reproducible seeds, 300/300 processes finished')

    for policy in hand:
        for replace in ('fifo', 'lru', 'clock'):
            out = run('./ossim', 'workloads/producer_consumer.txt', '--sched', policy,
                      '--quantum', '2', '--frames', '4', '--replace', replace)
            assert 'finished=2/2' in out, (policy, replace)
    for args in (['--processes','0'], ['--bursts','44'], ['--pages','2','--hot-pages','3'],
                 ['--burst-max','513'], ['--locality','1.1'], ['--io-probability','nan']):
        assert subprocess.run(['python3', 'gen/generate_workload.py'] + args,
                              capture_output=True).returncode != 0
    for args in (['--quantum','0'], ['--deadlock-every','-1'],
                 ['--deadlock-recovery','bad'], ['--deadlock-recovery','least-cpu']):
        assert subprocess.run(['./ossim', 'workloads/basic.txt'] + args,
                              capture_output=True).returncode != 0
snapshot = run('./build/deadlock_snapshot')
assert snapshot.splitlines() == ['SAFE snapshot begins', 'SAFE snapshot ends',
                                 'DEADLOCK t=5 pids: 2 3 4 5']
out = run('./ossim','workloads/deadlock.txt','--sched','rr','--quantum','2',
          '--no-paging','--deadlock-every','5','--max-ticks','60')
assert len(re.findall(r'^DEADLOCK ', out, re.M)) == 1
print('PASS  small and arrivals hand schedules, all process metrics, generator and integration')
