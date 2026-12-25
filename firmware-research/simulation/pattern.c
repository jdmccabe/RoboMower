/* Offline Cortex-M4 pattern experiment. No peripherals, RTOS or device I/O.
 * The host supplies a reference path clipped to the yard, broken at tile
 * boundaries. The controller chooses travel speed from simulated sensors.
 * All distances are mm, all angles tenths of degrees and all times ms. */
#include "logger.h"

#include "route.h"
_Static_assert(sizeof(rm_grip_input)==10 && sizeof(rm_grip_output)==4, "grip ABI");
unsigned simulate_grip(void *unused,const rm_grip_input *in,unsigned n,rm_grip_output *out) {
    (void)unused;
    if (!n || n>128) return 0;
    for (unsigned i=0;i<n;i++) if (!rm_limit_grip(in+i,out+i)) return 0;
    return n;
}

typedef rm_leg leg;
_Static_assert(sizeof(leg) == 36, "leg ABI");

typedef struct {
    rml_buffer log;
    rml_record ring[128];
    uint32_t now;
    rm_cursor cursor;
} world;
_Static_assert(sizeof(world) < 16384, "world RAM");

/* A virtual differential drive pivots at up to 60 degrees/s and follows
 * each straight chord exactly. Logging uses the portable onboard ARM core. */
unsigned simulate(world *w, const leg *legs, unsigned count, rml_record *out) {
    static const uint8_t session[16] = "simulation";
    if (!w->log.capacity && rml_init(&w->log, w->ring, 128, session)) return 0;
    if (!count || count > 128) return 0;
    for (unsigned i=0; i<count; ++i) {
        const leg *p = legs+i;
        rm_step step;
        if (!rm_advance(&w->cursor,p,&step)) return 0;
        unsigned speed=step.speed, pivot=step.pivot_ms, travel=step.travel_ms;
        if (w->now > 604800000u) return 0;
        unsigned start = w->now + pivot;
        w->now = start + travel;
        /* Log the end of each leg. Acquisition at 2.5 s is resampled by
         * the host from this higher-resolution motion trace. */
        rml_record r;
        for (unsigned j=0; j<sizeof(r); ++j) ((volatile uint8_t *)&r)[j]=0;
        r.monotonic_ms = w->now;
        r.x_mm = p->end_x;
        r.y_mm = p->end_y;
        r.heading_tenths = p->heading;
        r.slope_tenths = p->slope;
        r.roll_tenths = p->roll;
        r.pitch_tenths = p->pitch;
        r.wheel_right_mm_s = r.wheel_left_mm_s = (p->flags&RM_BACKING) ? -(int16_t)speed : (int16_t)speed;
        r.flags = p->flags;
        r.mower_state = 6;
        r.activity = step.cutting ? 3 : 1;
        r.blade_state = step.cutting ? 2 : 0;
        r.yaw_tenths = (int16_t)step.turn;
        if (rm_at_home(&w->cursor)) r.mower_state = 7;
        r.imu_clock_raw = start;
        if (rml_push(&w->log, &r)) return 0;
    }
    /* The in-memory ring retains the last 128 frames. Only read this batch. */
    for (unsigned i=0; i<count; ++i) {
        unsigned index = (w->log.head + w->log.count - count + i) % 128;
        const uint8_t *src = (const uint8_t *)&w->ring[index];
        for (unsigned j=0; j<sizeof(*out); ++j) ((uint8_t *)&out[i])[j]=src[j];
    }
    return count;
}
