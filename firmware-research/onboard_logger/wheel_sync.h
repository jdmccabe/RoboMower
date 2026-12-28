#ifndef RML_WHEEL_SYNC_H
#define RML_WHEEL_SYNC_H
#include <stdint.h>

/* One producer, shared monotonic millisecond epoch. The producer must
 * establish source timestamps independently of transport receipt times.
 * Neither a collector row timestamp nor a PC receipt qualifies. */
enum { RML_SOURCE_TIMES=1, RML_IMU_VALID=2, RML_WHEELS_VALID=4 };
typedef struct {
    uint32_t session, sequence, imu_ms, left_ms, right_ms, quality;
    int16_t yaw_tenths, left_mm_s, right_mm_s;
    uint16_t imu_raw_ms;
} rml_timed_motion;

typedef struct {
    uint32_t session, sequence, ms;
    int16_t yaw_tenths, left_mm_s, right_mm_s;
    uint16_t max_bracket_ms;
} rml_aligned_motion;

/* Supply three successive frames. Output belongs to the middle IMU
 * observation, one frame behind. Ignore output on any nonzero return. */
enum { RML_ALIGN_OK, RML_INVALID, RML_BREAK, RML_GAP, RML_SKEW };
int rml_align_motion(const rml_timed_motion frames[3], rml_aligned_motion *out);
#endif
