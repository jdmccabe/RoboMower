#include "wifi_uart.h"

#define REG32(address) (*(volatile uint32_t *)(uintptr_t)(address))
#define REG8(address) (*(volatile uint8_t *)(uintptr_t)(address))
#define BIT(n) (1u << (n))

#define PORT 0x20043cecu
#define DMA_CONTEXT 0x20042be0u
#define WIFI_STATE REG8(0x20045ce3u)
#define WIFI_PREVENT_RESTART REG8(0x20045d04u)
/* IPort row 0x22 is UART port 0. Gate both read and write before takeover. */
#define LINK_OPEN REG8(0x2000679cu)
#define PORT_OPEN REG8(PORT + 0x0cu)
#define STOCK_RX_BUFFER 0x2001deb4u
#define STOCK_TX_BUFFER 0x2001eeb4u
#define USART 0x40004c00u
#define SR REG32(USART)
#define DR REG32(USART + 4u)
#define BRR REG32(USART + 8u)
#define CR1 REG32(USART + 0x0cu)
#define CR2 REG32(USART + 0x10u)
#define CR3 REG32(USART + 0x14u)
#define UART_ENABLE (BIT(13) | BIT(3) | BIT(2))
#define UART_ERRORS 0x0fu
#define UART_TX_COMPLETE BIT(6)
#define UART_TX_EMPTY BIT(7)
#define UART_RX_DMA BIT(6)
#define UART_TX_DMA BIT(7)

#define GPIOA 0x40020000u
#define GPIOC 0x40020800u
#define GPIOJ 0x40022400u
#define BOOT_PIN BIT(12)
#define RESET_PIN BIT(15)
#define ODR(gpio) REG32((gpio) + 0x14u)
#define BSRR(gpio) REG32((gpio) + 0x18u)

#define DMA 0x40026000u
#define RX_STREAM (DMA + 0x40u)
#define TX_STREAM (DMA + 0x70u)
#define STREAM_CR(stream) REG32(stream)
#define STREAM_COUNT(stream) REG32((stream) + 4u)
#define STREAM_PERIPHERAL(stream) REG32((stream) + 8u)
#define STREAM_MEMORY(stream) REG32((stream) + 0x0cu)
#define STREAM_FIFO(stream) REG32((stream) + 0x14u)
#define RX_FLAGS (0x3du << 16)
#define TX_FLAGS 0x3du
#define RX_STATUS ((REG32(DMA) & RX_FLAGS) >> 16)
#define TX_STATUS (REG32(DMA + 4u) & TX_FLAGS)
#define DMA_ERRORS 0x0du
#define DMA_ENABLE BIT(0)
#define DMA_CIRCULAR BIT(8)
#define DMA_INCREMENT BIT(10)
#define DMA_CHANNEL4 BIT(27)
#define DMA_TO_PERIPHERAL BIT(6)
#define DMA_CONFIG_MASK ((7u << 25) | (3u << 6) | DMA_CIRCULAR | DMA_ENABLE)

#define NVIC_ISER0 REG32(0xe000e100u)
#define NVIC_ISER1 REG32(0xe000e104u)
#define NVIC_ICER0 REG32(0xe000e180u)
#define NVIC_ICER1 REG32(0xe000e184u)
#define NVIC_ICPR0 REG32(0xe000e280u)
#define NVIC_ICPR1 REG32(0xe000e284u)
#define DMA_IRQS (BIT(13) | BIT(15))
#define UART_IRQ BIT(52 - 32)

#define SRAM_FIRST 0x20000000u
#define SRAM_END 0x20050000u
#define STOCK_BAUD 460800u
#define ROM_BAUD 115200u
#define RX_RING_BYTES 4096u
#define RESET_MS 10u
#define BOOT_SETTLE_MS 20u
#define DMA_STOP_MS 10u
#define PROBE_MS 400u

/* Native routines expect thread context. Reopen resets both stock rings and
 * reinstalls their callbacks. The boot/reset pins stay under our ownership. */
static void set_rom_baud(void)
{
    ((void (*)(uint32_t, uint32_t))(uintptr_t)0x081388ebu)(0u, ROM_BAUD);
}

static void reopen_stock(void)
{
    ((void (*)(uint32_t))(uintptr_t)0x0810e235u)(0u);
}

static void barrier(void)
{
    __asm__ volatile ("dmb sy" ::: "memory");
}

static void mask_irqs(void)
{
    NVIC_ICER0 = DMA_IRQS;
    NVIC_ICER1 = UART_IRQ;
    __asm__ volatile ("dsb sy\n\tisb sy" ::: "memory");
}

static void clear_flags(void)
{
    REG32(DMA + 8u) = RX_FLAGS;
    REG32(DMA + 0x0cu) = TX_FLAGS;
    NVIC_ICPR0 = DMA_IRQS;
    NVIC_ICPR1 = UART_IRQ;
}

static bool stock_rx(void)
{
    const uint32_t flags = DMA_CHANNEL4 | DMA_CIRCULAR | DMA_ENABLE;
    return (STREAM_CR(RX_STREAM) & DMA_CONFIG_MASK) == flags &&
           STREAM_PERIPHERAL(RX_STREAM) == USART + 4u &&
           STREAM_MEMORY(RX_STREAM) == STOCK_RX_BUFFER &&
           REG32(PORT + 0x10u) == STOCK_RX_BUFFER && REG32(PORT + 0x14u) == STOCK_TX_BUFFER &&
           STREAM_COUNT(RX_STREAM) <= RX_RING_BYTES;
}

static bool stock_idle(void)
{
    return REG32(PORT) == USART && REG32(DMA_CONTEXT + 4u) == PORT &&
           REG8(DMA_CONTEXT + 8u) == 1u &&
           REG8(PORT + 0x20u) == 0u && PORT_OPEN == 1u &&
           REG32(PORT + 0x1cu) == STOCK_BAUD && BRR != 0u &&
           REG8(PORT + 0x18u) == 0u && WIFI_STATE == 0u &&
           LINK_OPEN == 1u && WIFI_PREVENT_RESTART == 0u &&
           REG32(DMA_CONTEXT + 0x24u) == REG32(DMA_CONTEXT + 0x2cu) &&
           (REG32(GPIOA) & 0x0fu) == 0x0au &&
           (REG32(GPIOA + 0x20u) & 0xffu) == 0x88u &&
           (REG32(GPIOC) >> 24 & 3u) == 1u &&
           (REG32(GPIOJ) >> 30 & 3u) == 1u &&
           (ODR(GPIOC) & BOOT_PIN) == 0u && (ODR(GPIOJ) & RESET_PIN) == 0u &&
           (CR1 & UART_ENABLE) == UART_ENABLE &&
           (CR3 & (UART_RX_DMA | UART_TX_DMA)) == (UART_RX_DMA | UART_TX_DMA) &&
           (SR & UART_TX_COMPLETE) != 0u &&
           (STREAM_CR(TX_STREAM) & DMA_ENABLE) == 0u && stock_rx();
}

static void stop_streams(void)
{
    CR3 &= ~(UART_RX_DMA | UART_TX_DMA);
    CR1 = 0u;
    STREAM_CR(RX_STREAM) &= ~DMA_ENABLE;
    STREAM_CR(TX_STREAM) &= ~DMA_ENABLE;
    barrier();
}

static bool streams_off(void)
{
    return ((STREAM_CR(RX_STREAM) | STREAM_CR(TX_STREAM)) & DMA_ENABLE) == 0u;
}

static void phase(rml_wifi_uart *link, uint8_t next, uint32_t now)
{
    link->phase_at = now;
    link->phase = next;
}

bool rml_wifi_uart_begin(rml_wifi_uart *link, uint32_t now, bool stopped)
{
    const uintptr_t address = (uintptr_t)link;
    if (!stopped || address < SRAM_FIRST || address > SRAM_END - sizeof(*link) ||
        address % _Alignof(rml_wifi_uart) != 0u || link->phase != RML_UART_IDLE)
        return false;

    uint32_t irq_state;
    __asm__ volatile ("mrs %0, primask\n\tcpsid i" : "=r"(irq_state) :: "memory");
    bool claimed = stock_idle();
    if (claimed) {
        link->stock_brr = BRR;
        link->irq_bank0 = NVIC_ISER0 & DMA_IRQS;
        link->irq_bank1 = NVIC_ISER1 & UART_IRQ;
        LINK_OPEN = 0u;
        WIFI_PREVENT_RESTART = 1u;
        PORT_OPEN = 0u;
        mask_irqs();
        stop_streams();
    }
    __asm__ volatile ("msr primask, %0" :: "r"(irq_state) : "memory");
    if (claimed) {
        rml_wifi_rom_init(&link->rom);
        link->received = 0u;
        link->started_at = now;
        phase(link, RML_UART_TAKEOVER, now);
    }
    return claimed;
}

static void stream_prepare(uint32_t stream, uint32_t buffer, uint32_t size)
{
    STREAM_PERIPHERAL(stream) = USART + 4u;
    STREAM_MEMORY(stream) = buffer;
    STREAM_COUNT(stream) = size;
    STREAM_FIFO(stream) = 0u;
    barrier();
}

static void enter_rom(rml_wifi_uart *link, uint32_t now)
{
    clear_flags();
    set_rom_baud();
    CR1 = 0u;
    CR2 = 0u;
    CR3 = 0u;
    (void)SR;
    (void)DR;
    stream_prepare(RX_STREAM, STOCK_RX_BUFFER, RML_WIFI_ROM_RX_LIMIT);
    STREAM_CR(RX_STREAM) = DMA_CHANNEL4 | DMA_INCREMENT | DMA_ENABLE;
    CR3 = UART_RX_DMA;
    CR1 = UART_ENABLE;
    BSRR(GPIOC) = BOOT_PIN;
    BSRR(GPIOJ) = RESET_PIN;
    phase(link, RML_UART_BOOT_RESET, now);
}

static void finish(rml_wifi_uart *link, uint8_t result, uint32_t now)
{
    link->outcome = result;
    BSRR(GPIOC) = BOOT_PIN << 16;
    BSRR(GPIOJ) = RESET_PIN;
    stop_streams();
    phase(link, RML_UART_DRAIN, now);
}

static void capture_status(rml_wifi_uart *link, uint32_t remaining,
                           uint32_t uart_status, uint32_t rx_flags, uint32_t tx_flags)
{
    link->snapshot.phase = link->phase;
    link->snapshot.uart_status = uart_status;
    link->snapshot.rx_flags = rx_flags;
    link->snapshot.tx_flags = tx_flags;
    link->snapshot.rx_remaining = remaining;
    link->snapshot.tx_remaining = STREAM_COUNT(TX_STREAM);
    link->snapshot.enabled_streams = (STREAM_CR(RX_STREAM) & DMA_ENABLE) |
                                     ((STREAM_CR(TX_STREAM) & DMA_ENABLE) << 1);
}

static void io_fault(rml_wifi_uart *link, uint32_t now, uint32_t remaining,
                     uint32_t uart_status, uint32_t rx_flags, uint32_t tx_flags)
{
    capture_status(link, remaining, uart_status, rx_flags, tx_flags);
    finish(link, RML_UART_IO_FAULT, now);
}

static void capture_deadline(rml_wifi_uart *link, uint8_t *prefix)
{
    const uint32_t remaining = STREAM_COUNT(RX_STREAM);
    capture_status(link, remaining, SR, RX_STATUS, TX_STATUS);
    link->deadline_rom_phase = link->rom.phase;
    /* TAKEOVER precedes initialization of the linear ROM receive buffer. */
    if (link->phase >= RML_UART_BOOT_RESET && remaining <= RML_WIFI_ROM_RX_LIMIT) {
        const uint32_t received = RML_WIFI_ROM_RX_LIMIT - remaining;
        const uint32_t count = received < RML_WIFI_UART_PREFIX_LIMIT ? received : RML_WIFI_UART_PREFIX_LIMIT;
        const volatile uint8_t *const rx = (const volatile uint8_t *)(uintptr_t)STOCK_RX_BUFFER;
        barrier();
        for (uint32_t i = 0u; i < count; ++i)
            prefix[i] = rx[i];
        link->prefix_length = count;
    }
}

static void exchange(rml_wifi_uart *link, uint32_t now)
{
    const uint32_t remaining = STREAM_COUNT(RX_STREAM);
    const uint32_t rx_flags = RX_STATUS;
    const uint32_t tx_flags = TX_STATUS;
    const uint32_t uart_status = SR;
    if (remaining > RML_WIFI_ROM_RX_LIMIT || RML_WIFI_ROM_RX_LIMIT - remaining < link->received ||
        ((rx_flags | tx_flags) & DMA_ERRORS) != 0u || (uart_status & UART_ERRORS) != 0u) {
        io_fault(link, now, remaining, uart_status, rx_flags, tx_flags);
        return;
    }
    const uint32_t received = RML_WIFI_ROM_RX_LIMIT - remaining;
    const uint8_t *const rx = (const uint8_t *)(uintptr_t)STOCK_RX_BUFFER;
    barrier();
    rml_wifi_rom_receive(&link->rom, rx + link->received, received - link->received);
    link->received = (uint16_t)received;
    if (link->rom.phase >= RML_WIFI_ROM_VERIFIED) {
        finish(link, RML_UART_ROM_RESULT, now);
        return;
    }
    if (remaining == 0u || (STREAM_CR(RX_STREAM) & DMA_ENABLE) == 0u) {
        io_fault(link, now, remaining, uart_status, rx_flags, tx_flags);
        return;
    }
    if ((STREAM_CR(TX_STREAM) & DMA_ENABLE) == 0u) {
        const uint32_t control = CR3 & ~UART_TX_DMA;
        CR3 = control;
        if ((uart_status & UART_TX_EMPTY) == 0u)
            return;
        uint8_t *const tx = (uint8_t *)(uintptr_t)STOCK_TX_BUFFER;
        const size_t size = rml_wifi_rom_request(&link->rom, tx, RML_WIFI_ROM_REQUEST_MAX);
        if (size != 0u) {
            REG32(DMA + 0x0cu) = TX_FLAGS;
            stream_prepare(TX_STREAM, STOCK_TX_BUFFER, size);
            STREAM_CR(TX_STREAM) = DMA_CHANNEL4 | DMA_INCREMENT | DMA_TO_PERIPHERAL | DMA_ENABLE;
            /* AN4031 section 4.3. Let the stream preload before the first request. */
            barrier();
            CR3 = control | UART_TX_DMA;
            if (link->tx_started == 0u)
                link->rx_before_first_tx = received;
            ++link->tx_started;
        }
    }
}

static void restore(rml_wifi_uart *link, uint32_t now)
{
    clear_flags();
    reopen_stock();
    if (PORT_OPEN != 1u || LINK_OPEN != 0u || WIFI_PREVENT_RESTART != 1u ||
        WIFI_STATE != 0u || BRR != link->stock_brr || (CR1 & UART_ENABLE) != UART_ENABLE ||
        (CR3 & (UART_RX_DMA | UART_TX_DMA)) != (UART_RX_DMA | UART_TX_DMA) ||
        !stock_rx() || (STREAM_CR(TX_STREAM) & DMA_ENABLE) != 0u) {
        mask_irqs();
        PORT_OPEN = 0u;
        LINK_OPEN = 0u;
        stop_streams();
        link->outcome = RML_UART_RESTORE_FAULT;
        phase(link, RML_UART_RECOVERY_REQUIRED, now);
        return;
    }
    /* The native reopen may enable IRQs. Restore exactly the three saved bits. */
    mask_irqs();
    NVIC_ISER0 = link->irq_bank0;
    NVIC_ISER1 = link->irq_bank1;
    barrier();
    BSRR(GPIOJ) = RESET_PIN << 16;
    LINK_OPEN = 1u;
    WIFI_PREVENT_RESTART = 0u;
    phase(link, RML_UART_DONE, now);
}

uint8_t rml_wifi_uart_step(rml_wifi_uart *link, uint32_t now, bool stopped,
                           uint8_t *deadline_prefix)
{
    const uint32_t elapsed = now - link->phase_at;
    if (link->phase >= RML_UART_TAKEOVER && link->phase <= RML_UART_REOPEN &&
        (PORT_OPEN != 0u || LINK_OPEN != 0u || WIFI_PREVENT_RESTART != 1u || WIFI_STATE != 0u)) {
        /* Another task touched the lease. Leave its registers alone. */
        link->outcome = RML_UART_RESTORE_FAULT;
        phase(link, RML_UART_RECOVERY_REQUIRED, now);
        return link->phase;
    }
    if (link->phase >= RML_UART_TAKEOVER && link->phase <= RML_UART_EXCHANGE) {
        if (!stopped) {
            finish(link, RML_UART_CANCELLED, now);
            return link->phase;
        }
        if (now - link->started_at >= PROBE_MS) {
            capture_deadline(link, deadline_prefix);
            rml_wifi_rom_timeout(&link->rom);
            finish(link, RML_UART_DEADLINE, now);
            return link->phase;
        }
    }
    switch (link->phase) {
    case RML_UART_TAKEOVER:
        if (streams_off())
            enter_rom(link, now);
        else if (elapsed >= DMA_STOP_MS)
            io_fault(link, now, STREAM_COUNT(RX_STREAM), SR, RX_STATUS, TX_STATUS);
        break;
    case RML_UART_BOOT_RESET:
        if (elapsed >= RESET_MS) {
            BSRR(GPIOJ) = RESET_PIN << 16;
            phase(link, RML_UART_BOOT_STRAP, now);
        }
        break;
    case RML_UART_BOOT_STRAP:
        if (elapsed >= RESET_MS) {
            BSRR(GPIOC) = BOOT_PIN << 16;
            phase(link, RML_UART_BOOT_SETTLE, now);
        }
        break;
    case RML_UART_BOOT_SETTLE:
        if (elapsed >= BOOT_SETTLE_MS) {
            phase(link, RML_UART_EXCHANGE, now);
            exchange(link, now);
        }
        break;
    case RML_UART_EXCHANGE:
        exchange(link, now);
        break;
    case RML_UART_DRAIN:
        if (elapsed >= RESET_MS) {
            if (streams_off())
                phase(link, RML_UART_REOPEN, now);
            else {
                link->outcome = RML_UART_RESTORE_FAULT;
                phase(link, RML_UART_RECOVERY_REQUIRED, now);
            }
        }
        break;
    case RML_UART_REOPEN:
        restore(link, now);
        break;
    default:
        break;
    }
    return link->phase;
}
