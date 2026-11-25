#ifndef RML_LOGGER_H
#define RML_LOGGER_H
#include <stdint.h>
#include <stddef.h>

#define RML_RECORD_BYTES 96u
#define RML_MAX_BATCH 128u
#define RML_MAX_SLOTS 1024u
#define RML_ALLOWED_FLAGS 0x0000ffffu

/* Raw measurements only. No actuator operation or cutting-credit flag exists. */
typedef struct {
    uint64_t sequence, monotonic_ms;
    uint8_t frame_id[16];
    int32_t x_mm, y_mm, z_mm, accuracy_mm;
    int16_t heading_tenths, heading_accuracy_tenths;
    int16_t roll_tenths, pitch_tenths, yaw_tenths, slope_tenths;
    int16_t wheel_right_mm_s, wheel_left_mm_s;
    int32_t wheel_right_counter, wheel_left_counter;
    uint16_t blade_rpm, acquisition_span_ms;
    uint32_t flags;
    uint8_t blade_state, mower_state, activity, reserved_byte;
    uint32_t imu_clock_raw, reserved_word, crc32;
} rml_record;

typedef struct {
    rml_record *slots;
    uint32_t capacity, head, count;
    uint64_t next_sequence, lost_total, offered_end, last_monotonic_ms;
    uint8_t session_id[16];
    uint8_t has_time;
} rml_buffer;

enum { RML_OK=0, RML_BAD_INPUT=1, RML_BAD_TIME=2, RML_SEQUENCE_END=3,
       RML_BAD_SESSION=4, RML_UNOFFERED_ACK=5 };

/* All calls belong to one logger task. Network/ISR callbacks must enqueue work. */
int rml_init(rml_buffer *log, rml_record *storage, uint32_t capacity, const uint8_t session_id[16]);
int rml_push(rml_buffer *log, const rml_record *sample);
uint32_t rml_copy_batch(rml_buffer *log, rml_record *output, uint32_t maximum);
/* Uploader must first authenticate the ACK and match its batch digest/session. */
int rml_retire(rml_buffer *log, const uint8_t session_id[16], uint64_t exclusive_end);
uint32_t rml_crc32(const void *bytes, size_t count);
/* zlib-compatible finalized CRC, starting with previous=0 for a new stream. */
uint32_t rml_crc32_extend(uint32_t previous, const void *bytes, size_t count);
uint32_t rml_state_bytes(void);
uint32_t rml_record_bytes(void);
#endif
