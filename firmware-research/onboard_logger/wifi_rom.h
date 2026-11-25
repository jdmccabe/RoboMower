#ifndef RML_WIFI_ROM_H
#define RML_WIFI_ROM_H

#include <stddef.h>
#include <stdint.h>

#define RML_WIFI_ROM_REQUEST_MAX 46u
#define RML_WIFI_ROM_RX_LIMIT 1024u

enum rml_wifi_rom_phase {
    RML_WIFI_ROM_SEND_SYNC, RML_WIFI_ROM_WAIT_SYNC,
    RML_WIFI_ROM_SEND_INFO, RML_WIFI_ROM_WAIT_INFO,
    RML_WIFI_ROM_VERIFIED, RML_WIFI_ROM_REFUSED, RML_WIFI_ROM_INVALID,
    RML_WIFI_ROM_RX_EXHAUSTED, RML_WIFI_ROM_TIMED_OUT
};

typedef struct {
    uint32_t security_flags, eco_version;
    uint16_t received;
    uint8_t phase, flash_crypt_count, status, error;
    uint8_t sync_count, sync_rom_value, slip, length;
    uint8_t frame[32];
} rml_wifi_rom;

/* Start a fresh probe after acquiring exclusive UART ownership. Each request
 * can be taken once. A partial/failed send ends the probe. The hardware driver
 * must enforce time limits and restore the normal radio boot for every outcome. */
void rml_wifi_rom_init(rml_wifi_rom *probe);
size_t rml_wifi_rom_request(rml_wifi_rom *probe, uint8_t *bytes, size_t capacity);
void rml_wifi_rom_receive(rml_wifi_rom *probe, const uint8_t *bytes, size_t size);
void rml_wifi_rom_timeout(rml_wifi_rom *probe);

#endif
