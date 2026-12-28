/*
 * sync.c: semaphores, resources and deadlock detection.
 */
#include <string.h>
#include "sync.h"
#include "kernel.h"

ksem_t     sems[MAX_SEMS];
int        nsems = 0;
resource_t resources[MAX_RES];
int        nres = 0;

/* Tick at which each pid last blocked in res_acquire(). A deadlocked set
 * cannot change once its last member blocks, so the largest of these over
 * the set is the tick at which that deadlock formed. */
static tick_t res_blocked_at[MAX_PROCS + 1];

ksem_t *sem_find(const char *name)
{
    for (int i = 0; i < nsems; i++) if (strcmp(sems[i].name, name) == 0) return &sems[i];
    return NULL;
}

ksem_t *sem_create(const char *name, int init)
{
    if (sem_find(name)) die("semaphore '%s' defined twice", name);
    if (nsems >= MAX_SEMS) die("too many semaphores");
    ksem_t *s = &sems[nsems++];
    strncpy(s->name, name, MAX_NAME - 1);
    s->value = init;
    q_init(&s->waiters);
    return s;
}

resource_t *res_find(const char *name)
{
    for (int i = 0; i < nres; i++) if (strcmp(resources[i].name, name) == 0) return &resources[i];
    return NULL;
}

resource_t *res_create(const char *name, int total)
{
    if (res_find(name)) die("resource '%s' defined twice", name);
    if (nres >= MAX_RES) die("too many resources");
    resource_t *r = &resources[nres++];
    memset(r, 0, sizeof(*r));
    strncpy(r->name, name, MAX_NAME - 1);
    r->total = r->available = total;
    q_init(&r->waiters);
    return r;
}

/* wait(S): if S > 0, take one and go on. Otherwise block in S's list. */
bool sync_wait(pcb_t *p, ksem_t *s)
{
    if (s->value > 0) {
        s->value--;
        trace("P%d wait(%s) -> %d", p->pid, s->name, s->value);
        return true;
    }
    trace("P%d wait(%s) blocks", p->pid, s->name);
    q_push(&s->waiters, p);
    proc_set_state(p, P_WAITING, W_SEM);
    return false;
}

/* signal(S): wake the first waiter, or S++ if nobody waits. */
void sync_signal(pcb_t *p, ksem_t *s)
{
    pcb_t *w = q_pop(&s->waiters);
    if (w) {
        trace("P%d signal(%s) wakes P%d", p->pid, s->name, w->pid);
        kernel_advance(w);                /* w goes past its `wait` op */
    } else {
        s->value++;
        trace("P%d signal(%s) -> %d", p->pid, s->name, s->value);
    }
}

bool res_acquire(pcb_t *p, resource_t *r, int n)
{
    if (n > r->total) die("P%d requests %d of '%s' but only %d exist", p->pid, n, r->name, r->total);
    if (r->available >= n && q_empty(&r->waiters)) {   /* no overtaking the waiters */
        r->available -= n;
        r->allocated[p->pid] += n;
        trace("P%d acquire(%s,%d) -> available %d", p->pid, r->name, n, r->available);
        return true;
    }
    r->requested[p->pid] = n;
    res_blocked_at[p->pid] = now;
    q_push(&r->waiters, p);
    proc_set_state(p, P_WAITING, W_RES);
    trace("P%d acquire(%s,%d) blocks (available %d)", p->pid, r->name, n, r->available);
    return false;
}

void res_release(pcb_t *p, resource_t *r, int n)
{
    if (r->allocated[p->pid] < n)
        die("P%d releases %d of '%s' but holds %d", p->pid, n, r->name, r->allocated[p->pid]);
    r->allocated[p->pid] -= n;
    r->available += n;
    trace("P%d release(%s,%d) -> available %d", p->pid, r->name, n, r->available);

    /* Give the instances to the waiters in FIFO order while they fit. */
    while (!q_empty(&r->waiters)) {
        pcb_t *w = q_peek(&r->waiters);
        int need = r->requested[w->pid];
        if (need > r->available) break;
        q_pop(&r->waiters);
        r->available -= need;
        r->allocated[w->pid] += need;
        r->requested[w->pid] = 0;
        trace("P%d granted %d of '%s'", w->pid, need, r->name);
        kernel_advance(w);
    }
}

/* Textbook multi-instance detection: Work starts at Available. A process
 * whose outstanding Request fits can eventually release its Allocation.
 * Processes holding no instances cannot be members of a resource deadlock.
 * This is a resource detector: semaphores have no ownership relation and
 * arbitrary future signal operations cannot be inferred by this algorithm. */
long deadlock_recoveries = 0, recovery_lost_cpu = 0;
long deadlock_checks = 0, deadlocks_found = 0, detection_delay_total = 0;
static unsigned long long last_deadlock;

static unsigned long long deadlocked_set(void)
{
    int work[MAX_RES];
    bool finish[MAX_PROCS] = { false };
    for (int j = 0; j < nres; j++) work[j] = resources[j].available;
    for (int i = 0; i < nprocs; i++) {
        bool holds = false;
        for (int j = 0; j < nres; j++)
            if (resources[j].allocated[procs[i].pid] > 0) holds = true;
        finish[i] = !holds;
    }
    bool progress;
    do {
        progress = false;
        for (int i = 0; i < nprocs; i++) {
            if (finish[i]) continue;
            int pid = procs[i].pid;
            bool fits = true;
            for (int j = 0; j < nres; j++)
                if (resources[j].requested[pid] > work[j]) fits = false;
            if (!fits) continue;
            for (int j = 0; j < nres; j++) work[j] += resources[j].allocated[pid];
            finish[i] = true;
            progress = true;
        }
    } while (progress);
    unsigned long long set = 0;
    for (int i = 0; i < nprocs; i++)
        if (!finish[i]) set |= 1ULL << (procs[i].pid - 1);
    return set;
}

/* Work a victim loses: the cpu ticks it ran since it last (re)started. */
static tick_t work_since_start(const pcb_t *p) { return p->cpu_time - p->lost_cpu; }

/* min-cost: the work lost now plus rollback_weight ticks for every earlier
 * rollback. The textbook (Sec. 8.7.2) suggests putting the number of
 * rollbacks in the cost factor against starvation. Weight 0 looks only at
 * the work, a very large weight only at the rollbacks first, so the weight
 * chooses a point between the two. */
static long victim_cost(const pcb_t *p)
{
    return work_since_start(p) + (long)cfg.rollback_weight * p->rollbacks;
}

/* Is p a better victim than v? highest-pid takes the largest pid; least-cpu
 * takes the least work since the last start; min-cost takes the smallest
 * victim_cost(); the largest pid on ties. With the guard, a process rolled
 * back fewer times always wins first, so a deadlock that keeps coming back
 * does not pick the same process every time when it has a choice. min-cost
 * does not use that rule: the rollbacks are already in its cost. */
static bool better_victim(const pcb_t *p, const pcb_t *v, bool guard)
{
    if (!v) return true;
    if (!strcmp(cfg.deadlock_recovery, "min-cost"))
        return victim_cost(p) != victim_cost(v) ? victim_cost(p) < victim_cost(v) : p->pid > v->pid;
    if (guard && p->rollbacks != v->rollbacks) return p->rollbacks < v->rollbacks;
    if (!strcmp(cfg.deadlock_recovery, "least-cpu") && work_since_start(p) != work_since_start(v))
        return work_since_start(p) < work_since_start(v);
    return p->pid > v->pid;
}

/* A process in the deadlocked set that recovery may choose. */
static bool candidate(const pcb_t *p, unsigned long long set)
{
    return (set & (1ULL << (p->pid - 1))) && p->state == P_WAITING && p->wait_reason == W_RES;
}

/* Choose the victim. Theme 8 guard (restart only, on unless --no-victim-guard):
 *  1. The candidate that arrived first (lowest pid on ties) is never chosen
 *     while there is another one. A restart keeps the arrival time, so the
 *     oldest unfinished process is never rolled back and always progresses:
 *     the system cannot livelock, and every process becomes the oldest one
 *     in time, so none is restarted forever.
 *  2. Among the others, fewer rollbacks first (see better_victim()), or
 *     with min-cost the smallest cost.
 * Rule 1 is needed with total rollback: rule 2 alone makes two processes
 * that meet in every round restart each other in turn, and neither finishes. */
static pcb_t *choose_victim(unsigned long long set, bool guard)
{
    pcb_t *oldest = NULL, *victim = NULL;
    if (guard)
        for (int i = 0; i < nprocs; i++)
            if (candidate(&procs[i], set) && (!oldest || procs[i].arrival < oldest->arrival))
                oldest = &procs[i];
    for (int i = 0; i < nprocs; i++)
        if (&procs[i] != oldest && candidate(&procs[i], set) && better_victim(&procs[i], victim, guard))
            victim = &procs[i];
    return victim ? victim : oldest;
}

void deadlock_check(void)
{
    deadlock_checks++;
    for (;;) {
        unsigned long long set = deadlocked_set();
        if (!set) { last_deadlock = 0; return; }
        if (set != last_deadlock) {
            tick_t formed = 0;
            printf("DEADLOCK t=%ld pids:", now);
            for (int pid = 1; pid <= nprocs; pid++)
                if (set & (1ULL << (pid - 1))) {
                    printf(" %d", pid);
                    if (res_blocked_at[pid] > formed) formed = res_blocked_at[pid];
                }
            printf("\n");
            deadlocks_found++;
            detection_delay_total += now - formed;
        }
        last_deadlock = set;
        if (!cfg.deadlock_recovery || !strcmp(cfg.deadlock_recovery, "none")) return;
        bool restart = cfg.deadlock_action && !strcmp(cfg.deadlock_action, "restart");
        pcb_t *victim = choose_victim(set, restart && cfg.victim_guard);
        if (!victim) return;
        tick_t lost = work_since_start(victim);
        if (restart)
            printf("RECOVERY t=%ld policy=%s victim=%d lost_cpu=%ld action=restart rollbacks=%d\n",
                   now, cfg.deadlock_recovery, victim->pid, lost, victim->rollbacks + 1);
        else
            printf("RECOVERY t=%ld policy=%s victim=%d lost_cpu=%ld\n", now,
                   cfg.deadlock_recovery, victim->pid, lost);
        recovery_lost_cpu += lost;
        deadlock_recoveries++;
        if (restart) kernel_restart(victim);
        else         kernel_abort(victim);
        /* Re-evaluate: one victim need not break several independent cycles. */
    }
}
