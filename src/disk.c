/* Single-disk FCFS, SSTF, SCAN and C-LOOK scheduling.
 *
 * The pending array is in submission order. A policy returns an index into
 * it, and strict comparisons keep the earliest request when distances or
 * cylinders tie.
 *
 * SSTF ignores direction and takes the request closest to the head. SCAN
 * serves requests at or ahead of the head in the current direction, then
 * reports the disk edge in via[0] and reverses; the trip to the edge is real
 * movement. C-LOOK serves requests ahead in the current direction, then
 * wraps straight to the extreme request on the other side without visiting
 * an edge, and keeps its direction; the jump is counted as real movement.
 */
#include <stdlib.h>
#include <string.h>
#include "disk.h"
#include "event.h"
#include "kernel.h"
#include "mem.h"

disk_sched_t *disk_sched = NULL;
long disk_total_movement = 0, disk_served = 0, disk_wait_total = 0;

static dreq_t pending[MAX_DISK_REQ];
static int    npending = 0;
static dreq_t active;
static bool   busy = false;
static int    head = 0;
static int    direction = +1;

/* FCFS */
static void fcfs_init(void) {}
static int  fcfs_pick(const dreq_t *p, int n, int h, int *dir, int via[2])
{
    (void)p; (void)n; (void)h; (void)dir; (void)via;
    return 0;                                   /* the oldest request */
}
static disk_sched_t ds_fcfs = { "fcfs", fcfs_init, fcfs_pick };

/* The pending array is submission order, and strict comparisons retain
 * that order for equal distances or equal cylinders. */
static int sstf_pick(const dreq_t *p, int n, int h, int *dir, int via[2])
{
    (void)dir; (void)via;
    int best = 0;
    for (int i = 1; i < n; i++)
        if (labs((long)p[i].cylinder - h) < labs((long)p[best].cylinder - h)) best = i;
    return best;
}
static disk_sched_t ds_sstf = { "sstf", fcfs_init, sstf_pick };

/* Nearest request at or ahead of the head in direction dir (+1 up, -1 down),
 * or -1 if every pending request lies behind the head. */
static int directional_pick(const dreq_t *p, int n, int h, int dir)
{
    int best = -1;
    for (int i = 0; i < n; i++) {
        long delta = ((long)p[i].cylinder - h) * dir;
        if (delta < 0) continue;
        if (best < 0 || delta < ((long)p[best].cylinder - h) * dir) best = i;
    }
    return best;
}
/* SCAN reports the edge through via[0] before reversing, so disk_kick()
 * counts the trip to the edge and the return trip as head movement. */
static int scan_pick(const dreq_t *p, int n, int h, int *dir, int via[2])
{
    int best = directional_pick(p, n, h, *dir);
    if (best >= 0) return best;
    via[0] = *dir > 0 ? cfg.cylinders - 1 : 0;
    *dir = -*dir;
    return directional_pick(p, n, h, *dir);
}
static disk_sched_t ds_scan = { "scan", fcfs_init, scan_pick };

static int clook_pick(const dreq_t *p, int n, int h, int *dir, int via[2])
{
    (void)via;
    int best = directional_pick(p, n, h, *dir);
    if (best >= 0) return best;
    /* Wrap to the opposite extreme request in the current direction.
     * No edge waypoint is used and the jump is real movement. */
    best = 0;
    for (int i = 1; i < n; i++)
        if ((*dir > 0 && p[i].cylinder < p[best].cylinder) ||
            (*dir < 0 && p[i].cylinder > p[best].cylinder)) best = i;
    return best;
}
static disk_sched_t ds_clook = { "clook", fcfs_init, clook_pick };

static disk_sched_t *all[] = { &ds_fcfs, &ds_sstf, &ds_scan, &ds_clook };

void disk_select_sched(const char *name)
{
    for (size_t i = 0; i < sizeof(all) / sizeof(all[0]); i++)
        if (strcmp(all[i]->name, name) == 0) { disk_sched = all[i]; disk_sched->init(); return; }
    die("unknown disk scheduler '%s' (fcfs, sstf, scan, clook)", name);
}

void disk_init(void)
{
    if (cfg.cylinders <= 0) die("--cylinders must be positive");
    if (cfg.head < 0 || cfg.head >= cfg.cylinders)
        die("--head must be in 0..%d", cfg.cylinders - 1);
    if (cfg.seek_speed <= 0) die("--seek-speed must be positive");
    if (cfg.seek_cost < 0 || cfg.transfer_cost < 0) die("disk costs must be >= 0");
    npending = 0; busy = false; head = cfg.head; direction = cfg.direction;
}

int  disk_head(void)    { return head; }
int  disk_pending(void) { return npending; }
bool disk_busy(void)    { return busy; }

/* If the disk is free, take the next request, move the head and add the
 * event for when it will be done. */
void disk_kick(void)
{
    if (busy || npending == 0) return;
    int via[2] = { -1, -1 };
    int i = disk_sched->pick(pending, npending, head, &direction, via);
    if (i < 0 || i >= npending) die("disk scheduler returned bad index %d", i);
    active = pending[i];
    for (int j = i; j < npending - 1; j++) pending[j] = pending[j + 1];
    npending--;

    long move = 0;
    int  at = head;
    for (int k = 0; k < 2; k++) {
        if (via[k] < 0) continue;
        if (via[k] >= cfg.cylinders) die("disk scheduler: via cylinder %d out of range", via[k]);
        move += labs((long)via[k] - at);
        at = via[k];
    }
    move += labs((long)active.cylinder - at);
    disk_total_movement += move;
    disk_wait_total     += now - active.submitted;
    head = active.cylinder;
    busy = true;
    tick_t service = (move * cfg.seek_cost + cfg.seek_speed - 1) / cfg.seek_speed
                     + cfg.transfer_cost;
    if (service < 1) service = 1;
    trace("DISK start %s P%d cyl %d (move %ld, done at t=%ld)",
          active.type == DR_PAGEIN ? "page-in" : "file-io",
          active.pid, active.cylinder, move, now + service);
    event_push(now + service, EV_DISK_DONE, active.pid);
}

void disk_submit(dreq_t r)
{
    if (npending >= MAX_DISK_REQ) die("disk queue overflow");
    if (r.cylinder < 0 || r.cylinder >= cfg.cylinders)
        die("P%d: cylinder %d out of range 0..%d", r.pid, r.cylinder, cfg.cylinders - 1);
    r.submitted = now;
    pending[npending++] = r;
    pcb_t *p = proc_by_pid(r.pid);
    if (p) p->disk_requests++;
    trace("DISK submit %s P%d cyl %d (queue %d)",
          r.type == DR_PAGEIN ? "page-in" : "file-io", r.pid, r.cylinder, npending);
}

void disk_on_complete(void)
{
    if (!busy) die("EV_DISK_DONE while the disk is idle");
    busy = false;
    disk_served++;
    pcb_t *p = proc_by_pid(active.pid);
    if (!p) die("disk completion for unknown pid %d", active.pid);

    if (active.type == DR_PAGEIN) {
        mem_install(active.frame);
        kernel_make_ready(p);              /* it will retry the same reference */
    } else {
        kernel_advance(p);                 /* the `disk C` op is done */
    }
    /* The kernel starts the next request with disk_kick() after all events
     * of this tick, so requests that arrive now also have a chance. */
}
