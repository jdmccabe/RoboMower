#ifndef RML_RETURN_REVIEW_H
#define RML_RETURN_REVIEW_H
#include <stdint.h>

/* Offline shadow decisions only, with no motion, acknowledgement or retry
 * interface. Never derive these positives from a cloud or public gate poll.
 * Each bit requires fresh affirmative evidence at the given source time.
 * SUPPORT and TRACTION require independent measurements, not just fault=0.
 * Route includes whole-body stopping margins and an unchanged allowed area. */
enum {
    RR_STOP_RELEASED=1, RR_NATIVE_LOCKS_CLEAR=2, RR_SUPPORT=4, RR_TRACTION=8,
    RR_LIFT_CLEAR=16, RR_TILT_CLEAR=32, RR_COLLISION_CLEAR=64, RR_BLADE_STOPPED=128,
    RR_INSIDE=256, RR_ROUTE_CLEAR=512, RR_POSITION_VERIFIED=1024,
    RR_DOCK_AVAILABLE=2048, RR_ENERGY_VERIFIED=4096, RR_LOCAL_AUTHORITY=8192,
    RR_REQUIRED=16383
};
typedef struct {
    /* Change stream on boot, route revision, sensor reset or authority change. */
    uint32_t stream, sequence, source_ms, evidence, error, native_blocks;
    /* Lower bound on energy available, upper bound on return plus docking.
     * Both are thousandths of usable pack capacity, never raw voltage. */
    uint32_t available, home_cost;
} rml_return_sample;
enum {
    RR_HOLD=0, RR_ASSIST, RR_WAIT, RR_HOME_DUE, RR_MONITOR, RR_CHARGING
};
/* Zero-initialized memory is unknown. CONTACT is a fresh local charging
 * indication, not a past request or geometric proximity to the dock. */
enum { RR_UNCERTAIN, RR_IDLE, RR_SENT, RR_CHARGE_CONFIRMED };
uint32_t rml_return_review(const rml_return_sample window[5], uint32_t now_ms,
                           uint32_t previous);
#endif
