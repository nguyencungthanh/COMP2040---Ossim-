/* Small deterministic policy-interface checks for boundary semantics. */
#include <assert.h>
#include <string.h>
#include "sched.h"
#include "mem.h"
#include "disk.h"
#include "sync.h"
#include "kernel.h"
static void setup(void)
{
    memset(procs, 0, sizeof(procs));
    nprocs = 3; now = 0; cfg.quantum = 2;
    for (int i = 0; i < nprocs; i++) {
        procs[i].pid = i + 1;
        procs[i].nops = 1;
        procs[i].ops[0].type = OP_CPU;
        procs[i].ops[0].remaining = 4;
    }
}
int main(void)
{
    setup();
    pcb_t *a = &procs[0], *b = &procs[1], *c = &procs[2];
    sched_select("srtf"); sched->enqueue(b);
    assert(!sched->should_preempt(a)); /* Equal burst never interrupts. */
    b->ops[0].remaining = 3;
    assert(sched->should_preempt(a));
    assert(sched->pick() == b);
    b->ops[0].remaining = c->ops[0].remaining = 2;
    sched->enqueue(c); sched->enqueue(b);
    assert(sched->pick() == c); /* Ready insertion order, not pid. */
    puts("PASS  SRTF strict preemption and FIFO ties");

    setup(); sched_select("prio"); a->priority = 2; b->priority = 3;
    sched->enqueue(b); a->quantum_used = 2;
    assert(!sched->should_preempt(a) && a->quantum_used == 0);
    b->priority = 2; a->quantum_used = 2;
    assert(sched->should_preempt(a));
    b->priority = 1; a->quantum_used = 0;
    assert(sched->should_preempt(a));
    puts("PASS  PRIO lower priorities do not consume an equal-priority turn");

    setup(); sched_select("mlfq");
    sched->enqueue(a); assert(sched->pick() == a); sched->on_dispatch(a);
    sched->on_tick(a); assert(a->level == 0);
    sched->on_tick(a); assert(a->level == 1 && a->quantum_used == 0);
    sched->on_tick(a); assert(a->quantum_used == 1);
    sched->enqueue(b); assert(sched->should_preempt(a)); sched->enqueue(a);
    assert(a->quantum_used == 1); /* Higher-level preemption preserves budget. */
    assert(sched->pick() == b); sched->on_dispatch(b); sched->on_tick(b);
    sched->enqueue(b); assert(b->level == 0 && b->quantum_used == 0);
    c->level = 2; c->quantum_used = 3; c->state = P_WAITING;
    now = 20; sched_before_tick(NULL);
    assert(a->level == 0 && a->quantum_used == 0 && c->level == 0 && c->quantum_used == 0);
    assert(sched->pick() == b && sched->pick() == a);
    puts("PASS  MLFQ demotion, early blocking, residual budget and idle boost");

    nframes = 3; memset(frames, 0, sizeof(frames));
    frames[0] = (frame_t){ .used=true, .loading=true, .last_used=0 };
    frames[1] = (frame_t){ .used=true, .last_used=2, .referenced=true };
    frames[2] = (frame_t){ .used=true, .last_used=3, .referenced=false };
    mem_select_replacer("lru"); assert(replacer->victim() == 1);
    mem_select_replacer("clock"); assert(replacer->victim() == 2);
    assert(frames[0].loading && !frames[1].referenced);
    puts("PASS  LRU and Clock skip loading frames, Clock advances second chance");

    dreq_t requests[3] = {{.cylinder=40}, {.cylinder=60}, {.cylinder=40}};
    int dir = 1, via[2] = {-1,-1}; cfg.cylinders = 200;
    disk_select_sched("sstf"); assert(disk_sched->pick(requests, 3, 50, &dir, via) == 0);
    disk_select_sched("scan"); assert(disk_sched->pick(requests, 3, 70, &dir, via) == 1);
    assert(via[0] == 199 && dir == -1);
    dir = -1; via[0] = -1;
    disk_select_sched("clook"); assert(disk_sched->pick(requests, 3, 30, &dir, via) == 1);
    assert(via[0] == -1 && dir == -1);
    puts("PASS  disk tie, SCAN edge and downward C-LOOK wrap");

    /* Both SCAN edges and both C-LOOK wrap directions: only SCAN reports an
     * edge through via[] and turns the head around. */
    dir = -1; via[0] = -1;
    disk_select_sched("scan"); assert(disk_sched->pick(requests, 3, 20, &dir, via) == 0);
    assert(via[0] == 0 && dir == 1);
    dir = 1; via[0] = -1;
    disk_select_sched("clook"); assert(disk_sched->pick(requests, 3, 70, &dir, via) == 0);
    assert(via[0] == -1 && dir == 1);
    puts("PASS  SCAN downward edge and upward C-LOOK wrap");

    /* Removing an aborting FIFO head must wake a follower even when the
     * victim held none of that resource. */
    setup(); nres = 0; nsems = 0;
    resource_t *r = res_create("A",1), *s = res_create("B",2);
    r->available=0; r->allocated[a->pid]=1;
    s->available=1; s->allocated[c->pid]=1;
    s->requested[a->pid]=2; s->requested[b->pid]=1;
    q_push(&s->waiters,a); q_push(&s->waiters,b);
    a->state=b->state=P_WAITING; a->wait_reason=b->wait_reason=W_RES;
    /* b finishes after its acquire, avoiding a scheduler dependency. */
    b->cur=0; b->nops=1;
    kernel_abort(a);
    assert(s->requested[b->pid] == 0 && s->allocated[b->pid] == 1);
    assert(b->state == P_TERMINATED);
    puts("PASS  recovery drains resource queues after removing a FIFO head");
    return 0;
}
