#include "upload.h"

#define ACK_HEADER_BYTES 128u

/* RMLG v1 record-schema SHA-256, cross-checked against onboard_protocol.py. */
static const uint8_t schema[32] = {
    0x4e, 0x8b, 0x99, 0xcc, 0x82, 0x25, 0xa2, 0x26,
    0x2d, 0xbe, 0x37, 0x5a, 0xeb, 0x85, 0x93, 0x6a,
    0x2e, 0x52, 0x5e, 0x56, 0xd1, 0x11, 0xf5, 0xfc,
    0xe7, 0x93, 0xf5, 0xce, 0x61, 0xd8, 0xa7, 0xd9
};

static void copy(uint8_t *destination, const uint8_t *source, size_t size) {
    for (size_t i = 0; i < size; ++i) destination[i] = source[i];
}

static void erase(volatile uint8_t *data, size_t size) {
    while (size--) *data++ = 0;
}

static void write_le(uint8_t *output, uint64_t value, size_t size) {
    for (size_t i = 0; i < size; ++i) {
        output[i] = (uint8_t)value;
        value >>= 8;
    }
}

static int nonzero(const uint8_t *data, size_t size) {
    uint8_t bits = 0;
    for (size_t i = 0; i < size; ++i) bits |= data[i];
    return bits != 0;
}

static int hmac(const rmlu_batch *batch, const uint8_t *data, size_t size,
    uint8_t tag[RMLU_KEY_BYTES]) {
    uint8_t pad[64], inner[32];
    for (size_t i = 0; i < sizeof(pad); ++i) {
        pad[i] = (uint8_t)(0x36u ^ (i < RMLU_KEY_BYTES ? batch->key[i] : 0u));
    }
    int ok = rmlu_sha256(pad, sizeof(pad), data, size, inner);
    if (ok == 1) {
        for (size_t i = 0; i < sizeof(pad); ++i) pad[i] ^= 0x6au;
        ok = rmlu_sha256(pad, sizeof(pad), inner, sizeof(inner), tag);
    }
    erase(inner, sizeof(inner));
    erase(pad, sizeof(pad));
    return ok == 1;
}

static void common_header(uint8_t *output, const char magic[4], uint16_t size,
    const rmlu_batch *batch) {
    copy(output, (const uint8_t *)magic, 4);
    output[4] = 1;
    output[5] = batch->flags;
    write_le(output + 6, size, 2);
    copy(output + 8, batch->device_id, 16);
    copy(output + 24, batch->session_id, 16);
    copy(output + 40, schema, sizeof(schema));
}

static int records_valid(const rmlu_batch *batch) {
    uint64_t first = batch->records[0].sequence;
    if (first > batch->next_sequence || batch->count > batch->next_sequence - first) return 0;
    uint64_t last_time = 0;
    for (uint32_t i = 0; i < batch->count; ++i) {
        const rml_record *row = &batch->records[i];
        if (row->sequence != first + i || row->monotonic_ms < last_time ||
            row->reserved_byte || row->reserved_word || (row->flags & ~RML_ALLOWED_FLAGS) ||
            row->crc32 != rml_crc32(row, offsetof(rml_record, crc32))) return 0;
        last_time = row->monotonic_ms;
    }
    return 1;
}

int rmlu_prepare(rmlu_pending *pending, const rmlu_batch *batch,
    uint8_t *packet, size_t capacity) {
    if (!pending) return RMLU_BAD_INPUT;
    if (pending->packet_bytes) return RMLU_PENDING;
    if (!packet || !batch || !batch->records || !batch->device_id || !batch->session_id ||
        !batch->key || !batch->count || batch->count > RML_MAX_BATCH ||
        (batch->flags & ~RMLU_COUNTERS_UNCERTAIN) || batch->lost_total > batch->next_sequence ||
        !nonzero(batch->device_id, 16) || !nonzero(batch->session_id, 16) ||
        !nonzero(batch->key, RMLU_KEY_BYTES)) return RMLU_BAD_INPUT;

    uint32_t body_bytes = batch->count * RML_RECORD_BYTES;
    uint32_t tag_offset = RMLU_HEADER_BYTES + body_bytes;
    uint32_t packet_bytes = tag_offset + RMLU_KEY_BYTES;
    if (capacity < packet_bytes || !records_valid(batch)) return RMLU_BAD_INPUT;

    uint64_t first = batch->records[0].sequence;
    common_header(packet, "RMLG", RMLU_HEADER_BYTES, batch);
    write_le(packet + 72, first, 8);
    write_le(packet + 80, batch->next_sequence, 8);
    write_le(packet + 88, batch->lost_total, 8);
    write_le(packet + 96, batch->count, 2);
    write_le(packet + 98, RML_RECORD_BYTES, 2);
    write_le(packet + 100, body_bytes, 4);
    write_le(packet + 104, 0, 4);
    write_le(packet + 108, rml_crc32(packet, 108), 4);
    copy(packet + RMLU_HEADER_BYTES, (const uint8_t *)batch->records, body_bytes);
    if (!hmac(batch, packet, tag_offset, packet + tag_offset)) return RMLU_CRYPTO_FAILED;

    uint8_t *ack = pending->expected_ack;
    common_header(ack, "RMAK", ACK_HEADER_BYTES, batch);
    write_le(ack + 72, first + batch->count, 8);
    write_le(ack + 80, batch->lost_total, 8);
    if (rmlu_sha256(NULL, 0, packet, packet_bytes, ack + 88) != 1) return RMLU_CRYPTO_FAILED;
    write_le(ack + 120, 0, 4);
    write_le(ack + 124, rml_crc32(ack, 124), 4);
    if (!hmac(batch, ack, ACK_HEADER_BYTES, ack + ACK_HEADER_BYTES)) return RMLU_CRYPTO_FAILED;

    pending->packet_bytes = packet_bytes;
    return RMLU_OK;
}

int rmlu_acknowledged(const rmlu_pending *pending, const uint8_t *reply,
    size_t size, uint64_t *exclusive_end) {
    if (!pending || !pending->packet_bytes || !reply || !exclusive_end || size != RMLU_ACK_BYTES) return 0;
    uint8_t difference = 0;
    for (size_t i = 0; i < RMLU_ACK_BYTES; ++i) difference |= (uint8_t)(reply[i] ^ pending->expected_ack[i]);
    if (difference) return 0;
    uint64_t end = 0;
    for (size_t i = 0; i < 8; ++i) end |= (uint64_t)pending->expected_ack[72 + i] << (8u * i);
    *exclusive_end = end;
    return 1;
}

int rmlu_frame_id(int32_t latitude_e7, int32_t longitude_e7, uint8_t id[16]) {
    if (!id || latitude_e7 < -900000000 || latitude_e7 > 900000000 ||
        longitude_e7 < -1800000000 || longitude_e7 > 1800000000) return 0;
    static const uint8_t domain[] = "RMLF1\0east-north-mm";
    uint8_t origin[8], digest[32];
    write_le(origin, (uint32_t)latitude_e7, 4);
    write_le(origin + 4, (uint32_t)longitude_e7, 4);
    if (rmlu_sha256(domain, sizeof(domain), origin, sizeof(origin), digest) != 1) return 0;
    copy(id, digest, 16);
    return 1;
}
