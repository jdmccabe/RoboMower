/* Offline Cortex-M4 pattern experiment. No peripherals, RTOS or device I/O.
 * The host supplies a reference path clipped to the yard, broken at tile
 * boundaries. The controller chooses travel speed from simulated sensors.
 * All distances are mm, all angles tenths of degrees and all times ms. */
#include "logger.h"

typedef struct {
    int32_t x, y, end_x, end_y;
    uint32_t length;
    int16_t heading, slope, roll, pitch, turn;
    uint16_t cruise;
    uint32_t flags;
} leg;
_Static_assert(sizeof(leg) == 36, "leg ABI");

typedef struct {
    rml_buffer log;
    rml_record ring[128];
    uint32_t now, next;
} world;
_Static_assert(sizeof(world) < 16384, "world RAM");

enum { NEW_RUN = 1, NO_TILT = 2, NO_DIRECTION = 4, ESTIMATE = 8 };

static int magnitude(int a) { return a < 0 ? -a : a; }

/* Replace this policy to compare candidate firmware on identical inputs. */
static unsigned demand(const leg *p) {
    unsigned speed = p->cruise;
    if (!(p->flags & NO_TILT)) {
        /* Illustrative derating, not a measured traction model. */
        unsigned load = (p->flags & NO_DIRECTION) ? p->slope :
                        magnitude(p->roll) + magnitude(p->pitch) / 2;
        if (load > 200) load = 200;
        speed = speed * (400 - load) / 400;
    }
    if (magnitude(p->turn) > 50 && speed > 200) speed = 200;
    return speed;
}

/* A virtual differential drive pivots at up to 60 degrees/s and follows
 * each straight chord exactly. Logging uses the portable onboard ARM core. */
unsigned simulate(world *w, const leg *legs, unsigned count, rml_record *out) {
    static const uint8_t session[16] = "simulation";
    if (!w->log.capacity && rml_init(&w->log, w->ring, 128, session)) return 0;
    if (!count || count > 128) return 0;
    for (unsigned i=0; i<count; ++i) {
        const leg *p = legs+i;
        if (!p->length || p->length > 1500 || p->cruise < 100 || p->cruise > 800) return 0;
        unsigned speed = demand(p);
        unsigned pivot = (magnitude(p->turn)*1000u + 599u) / 600u;
        unsigned travel = (p->length*1000u + speed-1u)/speed;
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
        r.wheel_right_mm_s = r.wheel_left_mm_s = (int16_t)speed;
        r.flags = p->flags;
        r.mower_state = 6;
        r.activity = 3;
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
