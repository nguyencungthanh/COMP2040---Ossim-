/* Boundary checks for src/mem.c: LRU ties, the Clock hand, and the
 * timestamps and reference bits kept by mem_access() and mem_install(). */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "mem.h"

static void three_frames(void)
{
    nframes = 3;
    memset(frames, 0, sizeof(frames));
    for (int i = 0; i < nframes; i++)
        frames[i] = (frame_t){ .used = true, .pid = 1, .page = i };
}

int main(void)
{
    /* LRU: the oldest last_used goes; on a tie, the lower frame index. */
    three_frames();
    frames[0].last_used = 5; frames[1].last_used = 5; frames[2].last_used = 7;
    mem_select_replacer("lru");
    assert(replacer->victim() == 0);
    frames[0].loading = true;                 /* page-in under way: not a victim */
    assert(replacer->victim() == 1);
    frames[0].loading = false; frames[0].last_used = 6;
    assert(replacer->victim() == 1);
    puts("PASS  LRU evicts the oldest reference, lower frame index on a tie");

    /* Clock: a full lap, a second chance, and the hand wrapping round. */
    three_frames();
    for (int i = 0; i < nframes; i++) frames[i].referenced = true;
    mem_select_replacer("clock");             /* hand at frame 0 */
    assert(replacer->victim() == 0);          /* one lap clears every bit */
    assert(!frames[1].referenced && !frames[2].referenced);
    frames[0].referenced = true;              /* new page installed in frame 0 */
    frames[1].referenced = true;              /* page in frame 1 hit */
    assert(replacer->victim() == 2);          /* hand at 1: frame 1 kept */
    assert(!frames[1].referenced && frames[0].referenced);
    frames[2].referenced = true;              /* new page installed in frame 2 */
    assert(replacer->victim() == 1);          /* hand wrapped to 0: frame 0 kept */
    assert(!frames[0].referenced && frames[2].referenced);
    puts("PASS  Clock full lap, second chance and wrap-around of the hand");

    /* Clock: the hand passes a loading frame without touching it. */
    frames[1].referenced = true;              /* new page installed in frame 1 */
    frames[2].loading = true; frames[2].referenced = false;
    assert(replacer->victim() == 0);          /* hand at 2: skipped, 0 has no bit */
    for (int i = 0; i < nframes; i++) frames[i].loading = true;
    assert(replacer->victim() == -1);
    assert(frames[1].referenced);             /* loading frames keep their bits */
    puts("PASS  Clock skips loading frames and finds none when all are loading");

    /* The generic paths: a fault reserves a frame with the bit clear,
     * install and hit set it, and free frames never move the hand. */
    memset(procs, 0, sizeof(procs));
    nprocs = 1; procs[0].pid = 1; procs[0].pages = 4;
    cfg.frames = 2; mem_init(); mem_select_replacer("clock");
    pcb_t *p = &procs[0];
    int f;
    now = 3;
    assert(mem_access(p, 2, &f) == MEM_FAULT && f == 0);
    assert(frames[0].loading && !frames[0].referenced && !p->page_table[2].valid);
    now = 6; mem_install(0);
    assert(!frames[0].loading && frames[0].referenced);
    assert(frames[0].loaded_at == 6 && frames[0].last_used == 6);
    assert(p->page_table[2].valid && p->page_table[2].frame == 0);
    frames[0].referenced = false;
    now = 9;
    assert(mem_access(p, 2, &f) == MEM_HIT && f == 0);
    assert(frames[0].referenced && frames[0].last_used == 9 && frames[0].loaded_at == 6);
    now = 10;
    assert(mem_access(p, 3, &f) == MEM_FAULT && f == 1);  /* free frame */
    now = 12; mem_install(1);
    now = 13;
    assert(mem_access(p, 1, &f) == MEM_FAULT && f == 0);  /* hand still at 0 */
    assert(!p->page_table[2].valid && p->page_table[3].valid);
    assert(mem_faults == 3 && mem_hits == 1 && mem_evictions == 1);
    puts("PASS  fault, install and hit keep the fields the policies read");
    return 0;
}
