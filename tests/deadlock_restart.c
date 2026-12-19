/* Theme 8: restart recovery and the victim guard on the textbook Section
 * 8.6.2 vector, with the real deadlock_check() and kernel_restart().
 * Textbook P0..P4 are simulator pids 1..5; P2's extra request for one C
 * makes pids 2,3,4,5 deadlocked.
 *
 * Round 1 (t=5): cpu so far is pid2=9, pid3=2, pid4=7, pid5=4.
 *   highest-pid restarts pid 5 (loses 4), least-cpu restarts pid 3 (loses 2).
 * The victim runs 2 more ticks and the same deadlock forms again.
 * Round 2 (t=10): the victim has rollbacks=1 and 2 ticks of new work.
 *   guard on : highest-pid -> pid 4 (loses 7), least-cpu -> pid 5 (loses 4)
 *   guard off: highest-pid -> pid 5 (loses 2), least-cpu -> pid 3 (loses 2)
 * so without the guard the same process is the victim both times.
 *
 * usage: deadlock_restart highest-pid|least-cpu on|off */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "sync.h"
#include "kernel.h"
#include "event.h"
#include "mem.h"

static const int allocation[5][3] = { {0,1,0}, {2,0,0}, {3,0,3}, {2,1,1}, {0,0,2} };
static const int request[5][3]    = { {0,0,0}, {2,0,2}, {0,0,1}, {1,0,0}, {0,0,2} };

/* Put every process back in the deadlocked state of the textbook. */
static void impose_deadlock(void)
{
    for (int j = 0; j < nres; j++) {
        resources[j].available = 0;
        for (int i = 0; i < nprocs; i++) {
            resources[j].allocated[i + 1] = allocation[i][j];
            resources[j].requested[i + 1] = request[i][j];
        }
    }
    for (int i = 1; i < nprocs; i++) {
        procs[i].state = P_WAITING;
        procs[i].wait_reason = W_RES;
    }
}

static void round_check(int victim, long lost, long rollbacks)
{
    pcb_t *v = proc_by_pid(victim);
    assert(v->state == P_NEW);            /* restarted, not terminated */
    assert(v->rollbacks == rollbacks);
    assert(v->lost_cpu == v->cpu_time);
    for (int j = 0; j < nres; j++) {
        assert(resources[j].allocated[victim] == 0);
        assert(resources[j].requested[victim] == 0);
    }
    event_t ev;                           /* it arrives again at the next tick */
    bool queued = event_pop(&ev);
    assert(queued && ev.type == EV_ARRIVAL && ev.pid == victim && ev.time == now + 1);
    assert(aborted == 0);
    printf("t=%ld victim=%d lost_cpu=%ld\n", now, victim, lost);
}

int main(int argc, char **argv)
{
    assert(argc == 3);
    bool hp = !strcmp(argv[1], "highest-pid");
    assert(hp || !strcmp(argv[1], "least-cpu"));
    assert(!strcmp(argv[2], "on") || !strcmp(argv[2], "off"));

    cfg.deadlock_recovery = argv[1];
    cfg.deadlock_action = "restart";
    cfg.victim_guard = !strcmp(argv[2], "on");
    cfg.deadlock_interval = 5;
    nprocs = 5; nframes = 0;
    event_init();
    res_create("A", 7); res_create("B", 2); res_create("C", 6);
    const long cpu[5] = { 0, 9, 2, 7, 4 };
    for (int i = 0; i < nprocs; i++) {
        procs[i].pid = i + 1;
        procs[i].cpu_time = cpu[i];
        procs[i].state = P_READY;
    }

    /* Round 1 */
    impose_deadlock();
    now = 5;
    deadlock_check();
    int first = hp ? 5 : 3;
    round_check(first, hp ? 4 : 2, 1);
    assert(deadlock_recoveries == 1);

    /* The victim runs 2 ticks from its new start, and blocks the same way. */
    proc_by_pid(first)->cpu_time += 2;
    impose_deadlock();
    now = 10;
    deadlock_check();
    int second;
    long lost;
    if (cfg.victim_guard) { second = hp ? 4 : 5; lost = hp ? 7 : 4; }
    else                  { second = first;      lost = 2; }
    round_check(second, lost, second == first ? 2 : 1);
    assert(deadlock_recoveries == 2);
    assert(recovery_lost_cpu == (hp ? 4 : 2) + lost);

    printf("PASS deadlock_restart %s guard=%s victims=%d,%d\n",
           argv[1], argv[2], first, second);
    return 0;
}
