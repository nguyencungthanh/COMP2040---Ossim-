/* Exercise deadlock detection and the real kernel_abort recovery path on
 * the textbook multi-instance vector. P0..P4 map to simulator pids 1..5. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "sync.h"
#include "kernel.h"
#include "mem.h"

int main(int argc, char **argv)
{
    const int allocation[5][3] = {
        {0,1,0}, {2,0,0}, {3,0,3}, {2,1,1}, {0,0,2}
    };
    const int request[5][3] = {
        {0,0,0}, {2,0,2}, {0,0,0}, {1,0,0}, {0,0,2}
    };
    assert(argc == 2);
    assert(!strcmp(argv[1], "highest-pid") || !strcmp(argv[1], "least-cpu"));

    memset(procs, 0, sizeof(procs));
    memset(resources, 0, sizeof(resources));
    memset(sems, 0, sizeof(sems));
    nprocs = 5; nsems = 0; nres = 0; nframes = 0; now = 5;
    cfg.deadlock_recovery = argv[1];
    cfg.deadlock_interval = 5;
    aborted = 0;
    deadlock_recoveries = 0;
    recovery_lost_cpu = 0;

    res_create("A", 7); res_create("B", 2); res_create("C", 6);
    for (int i = 0; i < nprocs; i++) {
        procs[i].pid = i + 1;
        procs[i].pages = 0;
        procs[i].state = i == 0 ? P_READY : P_WAITING;
        procs[i].wait_reason = i == 0 ? W_NONE : W_RES;
    }
    procs[1].cpu_time = 9;
    procs[2].cpu_time = 2;
    procs[3].cpu_time = 7;
    procs[4].cpu_time = 4;

    for (int j = 0; j < nres; j++) {
        resources[j].available = 0;
        q_init(&resources[j].waiters);
        for (int i = 0; i < nprocs; i++) {
            int pid = i + 1;
            resources[j].allocated[pid] = allocation[i][j];
            resources[j].requested[pid] = request[i][j];
        }
    }
    resources[2].requested[3] = 1;
    deadlock_check();

    int victim = !strcmp(argv[1], "highest-pid") ? 5 : 3;
    long lost_cpu = !strcmp(argv[1], "highest-pid") ? 4 : 2;
    assert(deadlock_recoveries == 1);
    assert(recovery_lost_cpu == lost_cpu);
    assert(aborted == 1);
    assert(procs[victim - 1].state == P_TERMINATED);
    for (int j = 0; j < nres; j++) {
        assert(resources[j].requested[victim] == 0);
        assert(resources[j].allocated[victim] == 0);
    }
    printf("PASS deadlock_recovery %s victim=%d lost_cpu=%ld\n",
           argv[1], victim, lost_cpu);
    return 0;
}
