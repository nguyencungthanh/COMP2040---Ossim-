/* Textbook detection vector snapshot: Operations in an ossim workload
 * request one resource at a time, so inject the simultaneous vectors here.
 * Textbook P0..P4 correspond to simulator pids1..5. */
#include <string.h>
#include "sync.h"
#include "kernel.h"
void kernel_advance(pcb_t *p) { (void)p; }
void kernel_abort(pcb_t *p) { (void)p; die("unexpected recovery in snapshot"); }
void kernel_restart(pcb_t *p) { (void)p; die("unexpected recovery in snapshot"); }
int main(void)
{
    const int allocation[5][3] = {
        {0,1,0}, {2,0,0}, {3,0,3}, {2,1,1}, {0,0,2}
    };
    const int request[5][3] = {
        {0,0,0}, {2,0,2}, {0,0,0}, {1,0,0}, {0,0,2}
    };
    cfg.deadlock_recovery = "none";
    nprocs = 5;
    res_create("A", 7); res_create("B", 2); res_create("C", 6);
    for (int j = 0; j < 3; j++) {
        resources[j].available = 0;
        for (int i = 0; i < 5; i++) {
            procs[i].pid = i + 1;
            resources[j].allocated[i+1] = allocation[i][j];
            resources[j].requested[i+1] = request[i][j];
        }
    }
    puts("SAFE snapshot begins");
    deadlock_check();
    puts("SAFE snapshot ends");
    resources[2].requested[3] = 1;
    now = 5;
    deadlock_check();
    deadlock_check(); /* Unchanged deadlock must not be printed twice. */
    return 0;
}
