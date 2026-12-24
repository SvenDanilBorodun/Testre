/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * What crosses between the link task and the bus task (spec B, B09): three forms, each for exactly
 * one writer and one reader, neither of which ever waits for the other.
 *
 *   bp_spsc_t    the two positions of a ring of slots the user owns: every entry arrives, in order.
 *   bp_latest_t  three slots of which each side owns one: the reader gets the newest whole value.
 *   bp_word_t    one 32-bit word that is whole by itself: a state, or a count. A state is stored (release)
 *                BEFORE the answer that rests on it is handed over, and read with acquire; a count stands for
 *                nothing but itself and needs no order. Two words that belong together are not this form.
 *
 * Which single words there are is a list of its own, held by test_native_hat_a_static.py: a new one is a
 * decision about its order, not a declaration.
 *
 * Portable C11: the barrier is the memory order of the one atomic word each hand-over turns on, never
 * `volatile`. On the ESP32's LX6 cores GCC makes an acquire or release access the access and a MEMW, and
 * the exchange a MEMW and an S32C1I loop, the instruction ESP-IDF's own cross-core spinlock turns on; a
 * build whose atomics became library calls is refused (tools/fwbuild.py::atomics_problems). A double
 * buffer would not do for the newest value: a reader slower than two publications reads the buffer being
 * written.
 */
#ifndef BP_XCORE_H
#define BP_XCORE_H

#include <stdatomic.h>
#include <stdint.h>

_Static_assert(ATOMIC_INT_LOCK_FREE == 2 && sizeof(atomic_uint_least32_t) == 4, "32-bit atomics must be lock-free");

/* A shared 32-bit word: the third form, and what the other two are made of. */
typedef _Atomic uint32_t bp_word_t;

/* ── a ring of `cap` slots (a power of two): entry i lives in slot i % cap ── */
typedef struct {
    bp_word_t head; /* entries ever written: the writer's */
    bp_word_t tail; /* entries ever read: the reader's */
} bp_spsc_t;

/* Writer: slots free now (the reader is done with them: acquire of tail). */
static inline uint32_t bp_spsc_room(bp_spsc_t *q, uint32_t cap)
{
    return cap - (atomic_load_explicit(&q->head, memory_order_relaxed) -
                  atomic_load_explicit(&q->tail, memory_order_acquire));
}

/* Writer: the slot of the next entry; fill it, then bp_spsc_push. */
static inline uint32_t bp_spsc_next(bp_spsc_t *q, uint32_t cap)
{
    return atomic_load_explicit(&q->head, memory_order_relaxed) % cap;
}

/* Writer: the filled slot belongs to the reader (release: its bytes before the position). */
static inline void bp_spsc_push(bp_spsc_t *q)
{
    atomic_store_explicit(&q->head, atomic_load_explicit(&q->head, memory_order_relaxed) + 1u, memory_order_release);
}

/* Reader: entries waiting (acquire of head: their bytes are whole). */
static inline uint32_t bp_spsc_waiting(bp_spsc_t *q)
{
    return atomic_load_explicit(&q->head, memory_order_acquire) -
           atomic_load_explicit(&q->tail, memory_order_relaxed);
}

/* Reader: the slot of the oldest entry, in place until bp_spsc_pop. */
static inline uint32_t bp_spsc_first(bp_spsc_t *q, uint32_t cap)
{
    return atomic_load_explicit(&q->tail, memory_order_relaxed) % cap;
}

/* Reader: done with the oldest entry's slot (release: every read of it before the position). */
static inline void bp_spsc_pop(bp_spsc_t *q)
{
    atomic_store_explicit(&q->tail, atomic_load_explicit(&q->tail, memory_order_relaxed) + 1u, memory_order_release);
}

/* ── the newest value: three slots, indices 0..2 ── */
#define BP_LATEST_SLOTS 3
#define BP_LATEST_NEW 4u /* set in `middle` by a publication, cleared by the reader taking it */

typedef struct {
    bp_word_t middle; /* the slot neither side owns, and BP_LATEST_NEW */
    uint32_t back;    /* the writer's slot */
    uint32_t front;   /* the reader's slot */
} bp_latest_t;

/* Before both sides start (a zeroed struct is not a valid one). */
static inline void bp_latest_init(bp_latest_t *l)
{
    atomic_init(&l->middle, 1u);
    l->back = 2u;
    l->front = 0u;
}

/* Writer: slot l->back is filled: swap it with the middle one (release: its bytes; acquire: the reader
 * has finished with the slot that comes back). */
static inline void bp_latest_publish(bp_latest_t *l)
{
    l->back = atomic_exchange_explicit(&l->middle, l->back | BP_LATEST_NEW, memory_order_acq_rel) &
              (BP_LATEST_NEW - 1u);
}

/* Reader: 1 when a value newer than the one in slot l->front was taken into it. */
static inline int bp_latest_take(bp_latest_t *l)
{
    if (!(atomic_load_explicit(&l->middle, memory_order_relaxed) & BP_LATEST_NEW)) return 0;
    l->front = atomic_exchange_explicit(&l->middle, l->front, memory_order_acq_rel) &
               (BP_LATEST_NEW - 1u);
    return 1;
}

#endif /* BP_XCORE_H */
