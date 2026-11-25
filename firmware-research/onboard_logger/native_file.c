#include "native_file.h"

static const uint8_t profile[32] = {
    0xd4,0xab,0xc1,0x83,0x27,0x11,0xc3,0xdf,0xeb,0x82,0x5b,0xd7,0x13,0xf7,0xeb,0x04,
    0xb9,0xcc,0xc6,0x13,0x4c,0xdf,0x23,0x1c,0x7c,0x61,0x26,0xc7,0x8c,0xdb,0x5a,0x28
};

static void copy(uint8_t *out, const uint8_t *in, size_t size)
{
    for (size_t i = 0; i < size; ++i) out[i] = in[i];
}

static void erase(volatile uint8_t *out, size_t size)
{
    while (size--) *out++ = 0;
}

static void little(uint8_t *out, uint64_t value, size_t size)
{
    for (size_t i = 0; i < size; ++i) { out[i] = (uint8_t)value; value >>= 8; }
}

static int nonzero(const uint8_t *data, size_t size)
{
    uint8_t bits = 0;
    for (size_t i = 0; i < size; ++i) bits |= data[i];
    return bits != 0u;
}

static int authenticate(const uint8_t key[32], const uint8_t *data, size_t size, uint8_t out[32])
{
    uint8_t pad[64], inner[32];
    for (size_t i = 0; i < sizeof(pad); ++i) pad[i] = (uint8_t)(0x36u ^ (i < 32u ? key[i] : 0u));
    int ok = rmlu_sha256(pad, sizeof(pad), data, size, inner);
    if (ok) {
        for (size_t i = 0; i < sizeof(pad); ++i) pad[i] ^= 0x6au;
        ok = rmlu_sha256(pad, sizeof(pad), inner, sizeof(inner), out);
    }
    erase(pad, sizeof(pad)); erase(inner, sizeof(inner));
    return ok;
}

int rmln_prepare(rmln_pending *pending, const rmln_file *file, uint8_t *packet, size_t capacity)
{
    if (!pending) return RMLU_BAD_INPUT;
    if (pending->packet_bytes) return RMLU_PENDING;
    if (!file || !packet || !file->device || !file->key || !file->raw ||
        !file->serial || !file->size || file->size > RMLN_FILE_LIMIT ||
        !nonzero(file->device,16u) || !nonzero(file->key,32u)) return RMLU_BAD_INPUT;
    uint32_t tag = RMLN_HEADER_BYTES + file->size;
    if (capacity < tag + 32u) return RMLU_BAD_INPUT;
    copy(packet,(const uint8_t *)"RMCF",4u);
    packet[4] = 1; packet[5] = 0;
    little(packet+6,RMLN_HEADER_BYTES,2u);
    copy(packet+8,file->device,16u);
    little(packet+24,file->serial,4u); little(packet+28,8u,4u);
    little(packet+32,file->file_number,8u);
    copy(packet+40,profile,32u);
    if (!rmlu_sha256(NULL,0u,file->raw,file->size,packet+72)) return RMLU_CRYPTO_FAILED;
    little(packet+104,file->size,4u); little(packet+108,0u,4u);
    little(packet+112,rml_crc32(packet,112u),4u);
    copy(packet+RMLN_HEADER_BYTES,file->raw,file->size);
    if (!authenticate(file->key,packet,tag,packet+tag)) return RMLU_CRYPTO_FAILED;
    uint8_t *ack = pending->expected_ack;
    copy(ack,(const uint8_t *)"RMCA",4u); ack[4] = 1; ack[5] = 0;
    little(ack+6,RMLN_ACK_BYTES,2u); copy(ack+8,file->device,16u);
    little(ack+24,file->serial,4u); little(ack+28,8u,4u); little(ack+32,file->file_number,8u);
    copy(ack+40,packet+72,32u);
    if (!rmlu_sha256(NULL,0u,packet,tag+32u,ack+72)) return RMLU_CRYPTO_FAILED;
    little(ack+104,rml_crc32(ack,104u),4u);
    if (!authenticate(file->key,ack,108u,ack+108)) return RMLU_CRYPTO_FAILED;
    pending->packet_bytes = tag + 32u;
    return RMLU_OK;
}

int rmln_acknowledged(const rmln_pending *pending, const uint8_t *reply, size_t size)
{
    if (!pending || !pending->packet_bytes || !reply || size != RMLN_ACK_BYTES) return 0;
    uint8_t different = 0;
    for (size_t i = 0; i < RMLN_ACK_BYTES; ++i) different |= (uint8_t)(pending->expected_ack[i] ^ reply[i]);
    return different == 0u;
}
