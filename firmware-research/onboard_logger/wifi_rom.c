#include "wifi_rom.h"

/* ESP32-S3 ROM serial protocol. No generic opcode, memory write, flash
 * operation or stub loader is exposed by this component. */
#define SYNC 0x08u
#define SECURITY_INFO 0x14u
#define ESP32_S3_ID 9u
#define DELIMITER 0xc0u
#define ESCAPE 0xdbu

enum { OUTSIDE_FRAME, IN_FRAME, ESCAPED };

void rml_wifi_rom_init(rml_wifi_rom *probe) {
    uint8_t *bytes = (uint8_t *)probe;
    for (size_t i = 0; i < sizeof(*probe); ++i) bytes[i] = 0;
}

size_t rml_wifi_rom_request(rml_wifi_rom *probe, uint8_t *bytes, size_t capacity) {
    const int sync = probe->phase == RML_WIFI_ROM_SEND_SYNC;
    if (!sync && probe->phase != RML_WIFI_ROM_SEND_INFO) return 0;
    const size_t size = sync ? RML_WIFI_ROM_REQUEST_MAX : 10u;
    if (capacity < size) return 0;
    for (size_t i = 0; i < size; ++i) bytes[i] = 0;
    bytes[0] = bytes[size - 1] = DELIMITER;
    bytes[2] = sync ? SYNC : SECURITY_INFO;
    if (sync) {
        bytes[3] = 36;
        bytes[9] = bytes[10] = 0x07;
        bytes[11] = 0x12;
        bytes[12] = 0x20;
        for (size_t i = 13; i < size - 1; ++i) bytes[i] = 0x55;
    }
    probe->phase = sync ? RML_WIFI_ROM_WAIT_SYNC : RML_WIFI_ROM_WAIT_INFO;
    probe->slip = OUTSIDE_FRAME;
    probe->length = 0;
    return size;
}

static uint32_t u32(const uint8_t *bytes) {
    return (uint32_t)bytes[0] | (uint32_t)bytes[1] << 8 |
        (uint32_t)bytes[2] << 16 | (uint32_t)bytes[3] << 24;
}

static void finish_frame(rml_wifi_rom *probe) {
    const uint8_t *frame = probe->frame;
    const int sync = probe->phase == RML_WIFI_ROM_WAIT_SYNC;
    const unsigned length = probe->length;
    if (length < 2 || frame[0] != 1 || frame[1] != (sync ? SYNC : SECURITY_INFO)) return;
    if (length < 12 || frame[2] != length - 8u || frame[3] != 0) {
        probe->phase = RML_WIFI_ROM_INVALID;
        return;
    }
    probe->status = frame[length - 4u];
    probe->error = frame[length - 3u];
    if (probe->status) {
        probe->phase = RML_WIFI_ROM_REFUSED;
        return;
    }
    if (sync) {
        if (length != 12) {
            probe->phase = RML_WIFI_ROM_INVALID;
            return;
        }
        if (u32(frame + 4)) probe->sync_rom_value = 1;
        if (++probe->sync_count == 8) {
            probe->phase = probe->sync_rom_value ? RML_WIFI_ROM_SEND_INFO : RML_WIFI_ROM_INVALID;
        }
        return;
    }
    if (length != 32 || u32(frame + 4) != 0 || u32(frame + 20) != ESP32_S3_ID) {
        probe->phase = RML_WIFI_ROM_INVALID;
        return;
    }
    probe->security_flags = u32(frame + 8);
    probe->flash_crypt_count = frame[12];
    probe->eco_version = u32(frame + 24);
    probe->phase = RML_WIFI_ROM_VERIFIED;
}

static int waiting(const rml_wifi_rom *probe) {
    return probe->phase == RML_WIFI_ROM_WAIT_SYNC || probe->phase == RML_WIFI_ROM_WAIT_INFO;
}

void rml_wifi_rom_receive(rml_wifi_rom *probe, const uint8_t *bytes, size_t size) {
    for (size_t i = 0; i < size && waiting(probe); ++i) {
        if (probe->received == RML_WIFI_ROM_RX_LIMIT) {
            probe->phase = RML_WIFI_ROM_RX_EXHAUSTED;
            return;
        }
        ++probe->received;
        uint8_t byte = bytes[i];
        if (byte == DELIMITER) {
            if (probe->slip == IN_FRAME) finish_frame(probe);
            probe->slip = IN_FRAME;
            probe->length = 0;
            continue;
        }
        if (probe->slip == OUTSIDE_FRAME) continue;
        if (probe->slip == ESCAPED) {
            if (byte != 0xdc && byte != 0xdd) {
                probe->slip = OUTSIDE_FRAME;
                continue;
            }
            byte = byte == 0xdc ? DELIMITER : ESCAPE;
            probe->slip = IN_FRAME;
        } else if (byte == ESCAPE) {
            probe->slip = ESCAPED;
            continue;
        }
        if (probe->length == sizeof(probe->frame)) probe->slip = OUTSIDE_FRAME;
        else probe->frame[probe->length++] = byte;
    }
    if (probe->received == RML_WIFI_ROM_RX_LIMIT && probe->phase < RML_WIFI_ROM_VERIFIED) {
        probe->phase = RML_WIFI_ROM_RX_EXHAUSTED;
    }
}

void rml_wifi_rom_timeout(rml_wifi_rom *probe) {
    if (probe->phase < RML_WIFI_ROM_VERIFIED) probe->phase = RML_WIFI_ROM_TIMED_OUT;
}
