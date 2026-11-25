#ifndef RML_NATIVE_FILE_H
#define RML_NATIVE_FILE_H

#include "upload.h"

#define RMLN_HEADER_BYTES 116u
#define RMLN_ACK_BYTES 140u
#define RMLN_FILE_LIMIT 32768u
#define RMLN_PACKET_LIMIT (RMLN_HEADER_BYTES + RMLN_FILE_LIMIT + 32u)

typedef struct {
    const uint8_t *device, *key, *raw;
    uint32_t serial, size;
    uint64_t file_number;
} rmln_file;

typedef struct {
    uint8_t expected_ack[RMLN_ACK_BYTES];
    uint32_t packet_bytes;
} rmln_pending;

/* Zero pending before its first use. Keep the exact packet until the durable
 * ACK verifies. These functions never open, change, or remove a mower file. */
int rmln_prepare(rmln_pending *pending, const rmln_file *file,
    uint8_t *packet, size_t capacity);
int rmln_acknowledged(const rmln_pending *pending, const uint8_t *reply, size_t size);

#endif
