#ifndef RML_FIX_WATCH_H
#define RML_FIX_WATCH_H
#include <stdint.h>

/* Stationary EPOS diagnostics only. No action, latch or route output.
 * Use a new stream id on restart, origin change or loss of continuity.
 * Source times are acquisition times on one clock, not collector receipts.
 * Set a bit only for fresh, positive evidence at that fix. */
enum {
    FIX_READY=1, FIX_RELIABLE=2, FIX_TRUSTED=4, FIX_SENSOR_OK=8,
    FIX_SOURCE_TIME=16, FIX_WHEELS_STILL=32, FIX_INSIDE=64,
    FIX_INTERLOCKS_CLEAR=128, FIX_COMPLETE=256
};
typedef struct {
    uint32_t stream, sequence, source_ms, evidence;
    int32_t x_mm, y_mm, heading_tenths;
    uint32_t xy_error_mm, heading_error_tenths;
    int32_t speed_mm_s, blade_rpm, fault, pitch_tenths, roll_tenths;
} rml_fix_sample;
enum {
    WATCH_UNKNOWN=1, WATCH_STREAM=2, WATCH_TIME=4, WATCH_SIGNAL=8,
    WATCH_ACCURACY=16, WATCH_MOVING=32, WATCH_FAULT=64,
    WATCH_BOUNDARY=128, WATCH_INTERLOCK=256, WATCH_CONFLICT=512,
    WATCH_ATTITUDE=1024
};
/* Return all observed issues, including unknown safety evidence. Even
 * zero means only three consistent samples, never permission to move. */
uint32_t rml_fix_issues(const rml_fix_sample samples[3], uint32_t now_ms);

/* Separate snapshots of decoded Main 112.3 public gate reports. Even
 * successful reads have no common source time, physical STOP switch
 * measurement or rear clearance. Never convert to FIX_INTERLOCKS_CLEAR. */
enum {
    GATE_UNVERIFIED=1, GATE_INVALID=2, GATE_STOP=4, GATE_ACK=8,
    GATE_LIFT=16, GATE_TILT=32, GATE_COLLISION=64, GATE_OUTSIDE=128,
    GATE_WHEEL_BLOCK=256, GATE_BLADE_BLOCK=512, GATE_SENSOR_FAULT=1024,
    GATE_INCONSISTENT=2048, GATE_RECORDED_HAZARD=4096
};
/* 1 software STOP, 4 summary, 14 wheel, 18 blade, 3 wheel and 5 blade
 * acknowledgement booleans in schema order. Never pad missing replies. */
uint32_t rml_gate_observation(const uint8_t *flags, uint32_t length);
#endif
