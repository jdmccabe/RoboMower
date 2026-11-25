#ifndef RML_WIFI_UART_H
#define RML_WIFI_UART_H

#include <stdbool.h>
#include <stdint.h>
#include "wifi_rom.h"

#define RML_WIFI_UART_PREFIX_LIMIT 128u

enum rml_wifi_uart_phase {
    RML_UART_IDLE, RML_UART_TAKEOVER, RML_UART_BOOT_RESET, RML_UART_BOOT_STRAP,
    RML_UART_BOOT_SETTLE, RML_UART_EXCHANGE, RML_UART_DRAIN, RML_UART_REOPEN,
    RML_UART_DONE, RML_UART_RECOVERY_REQUIRED
};

enum rml_wifi_uart_outcome {
    RML_UART_NO_RESULT, RML_UART_ROM_RESULT, RML_UART_CANCELLED,
    RML_UART_DEADLINE, RML_UART_IO_FAULT, RML_UART_RESTORE_FAULT
};

typedef struct {
    uint32_t phase, uart_status, rx_flags, tx_flags;
    uint32_t rx_remaining, tx_remaining, enabled_streams;
} rml_wifi_uart_snapshot;

typedef struct {
    rml_wifi_rom rom;
    uint32_t started_at, phase_at;
    uint32_t stock_brr, irq_bank0, irq_bank1;
    uint16_t received;
    uint8_t phase, outcome;
    rml_wifi_uart_snapshot snapshot;
    uint32_t tx_started, rx_before_first_tx, deadline_rom_phase, prefix_length;
} rml_wifi_uart;

/* Fixed addresses for Main 40.16_Main-App-P21NA_112.3 only. The caller must
 * pin that image, serialize against the radio task and in-flight IPort calls,
 * and provide zeroed SRAM state. The controller uses the claimed UART4's
 * existing DMA buffers. On RECOVERY_REQUIRED keep the link closed until
 * hardware recovery. Run steps from the owning task, never an ISR or timer
 * service callback. Supply monotonic uint32_t milliseconds and a fresh stop
 * permit and a caller-owned buffer of at least RML_WIFI_UART_PREFIX_LIMIT
 * bytes for the deadline capture. No call may run concurrently with another. */
bool rml_wifi_uart_begin(rml_wifi_uart *link, uint32_t now, bool stopped);
uint8_t rml_wifi_uart_step(rml_wifi_uart *link, uint32_t now, bool stopped,
                           uint8_t *deadline_prefix);

#endif
