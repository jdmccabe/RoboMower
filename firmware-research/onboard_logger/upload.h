#ifndef RML_UPLOAD_H
#define RML_UPLOAD_H

#include "logger.h"

#define RMLU_HEADER_BYTES 112u
#define RMLU_ACK_BYTES 160u
#define RMLU_KEY_BYTES 32u
#define RMLU_MAX_PACKET (RMLU_HEADER_BYTES + RML_MAX_BATCH * RML_RECORD_BYTES + RMLU_KEY_BYTES)
#define RMLU_COUNTERS_UNCERTAIN 1u

typedef struct {
    const rml_record *records;
    const uint8_t *device_id, *session_id, *key;
    uint64_t next_sequence, lost_total;
    uint32_t count;
    uint8_t flags;
} rmlu_batch;

typedef struct {
    uint8_t expected_ack[RMLU_ACK_BYTES];
    uint32_t packet_bytes;
} rmlu_pending;

enum { RMLU_OK, RMLU_BAD_INPUT, RMLU_PENDING, RMLU_CRYPTO_FAILED };

/* Start with a zeroed pending struct. The single uploader task owns pending
 * and the separate packet buffer. Retransmit those exact bytes after a lost
 * reply. Release pending only after the caller commits source retirement. */
int rmlu_prepare(rmlu_pending *pending, const rmlu_batch *batch,
    uint8_t *packet, size_t capacity);
int rmlu_acknowledged(const rmlu_pending *pending, const uint8_t *reply,
    size_t size, uint64_t *exclusive_end);

/* Horizontal east/north frame for a native origin in 0.1 microdegrees. */
int rmlu_frame_id(int32_t latitude_e7, int32_t longitude_e7, uint8_t id[16]);

/* Hash two ranges in order in a private software context. An empty range
 * may have a null pointer. Return 1 on success. */
int rmlu_sha256(const uint8_t *prefix, size_t prefix_size,
    const uint8_t *data, size_t data_size, uint8_t digest[32]);

#endif
