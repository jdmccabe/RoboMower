/* Temporary Main 112.3 diagnostic. The stock UART DMA poll drives the
 * exchange in its existing GTM task, including when the radio link is down. */
#include "wifi_uart.h"

#define NATIVE(address, type) ((type)(uintptr_t)((address) | 1u))
#define READ32(address) (*(volatile uint32_t *)(uintptr_t)(address))
#define READ8(address) (*(volatile uint8_t *)(uintptr_t)(address))
#define STOCK_POLL 0x08139399u
#define TIMER_POOL 0x20022ab4u
#define TIMER_COUNT 395u
#define PROBE_MAGIC 0x31525052u
#define RESULT_INDEX 0x524d5504u
#define REPORT_WORDS 23u
#define CLAIM_PENDING 1u
#define ACK_GRACE_MS 500u
#define ARM_DEADLINE_MS 1500u
#define HEAP_CONTROL 0x20009698u
#define HEAP_FIRST 0x200096b0u
#define HEAP_END 0x2001dea8u
#define HEAP_RESERVE 256u

enum probe_status {
    PROBE_IDLE, PROBE_ARMED, PROBE_ACTIVE, PROBE_FINISHED,
    PROBE_REFUSED, PROBE_RECOVERY_REQUIRED
};

typedef struct {
    uint32_t event, argument, callback, timer, period;
    uint8_t category, used, starting, repeat, running, queued;
    uint8_t padding[2];
} gtm_timer;

typedef struct {
    uint32_t words[REPORT_WORDS];
    uint8_t prefix[RML_WIFI_UART_PREFIX_LIMIT];
} probe_report;

typedef struct {
    uint32_t magic, descriptor, armed_at, finished_at;
    uint32_t status;
    rml_wifi_uart uart;
    probe_report report;
} probe_context;

typedef struct {
    uint32_t link;
    uint16_t major, minor, reserved, length;
    const uint32_t *argument;
} request;

typedef void (*response)(const request *, uint32_t, uint32_t, const void *);
typedef void (*handler)(const request *, response);
typedef uint32_t (*read_scalar)(void);
typedef uint32_t (*read_word)(uint32_t);

_Static_assert(sizeof(gtm_timer) == 28u, "Main timer descriptor width");
_Static_assert(offsetof(gtm_timer, category) == 0x14u, "Main timer category");
_Static_assert(offsetof(request, argument) == 12u, "Main dispatch frame");
_Static_assert(offsetof(probe_report, prefix) == REPORT_WORDS * sizeof(uint32_t), "Probe reply prefix layout");

static const uint32_t idle_report[REPORT_WORDS] = {PROBE_MAGIC, 3u};

static void poll_probe(uint32_t event, uint32_t argument);

static uint32_t lock(void)
{
    uint32_t previous;
    __asm__ volatile ("mrs %0, primask\n\tcpsid i" : "=r"(previous) :: "memory");
    return previous;
}

static void unlock(uint32_t previous)
{
    __asm__ volatile ("dmb sy\n\tmsr primask, %0" :: "r"(previous) : "memory");
}

static bool in_sram(uint32_t address, uint32_t bytes)
{
    return address >= 0x20000000u && address <= 0x20050000u - bytes &&
           (address & 3u) == 0u;
}

static volatile gtm_timer *poll_timer(void)
{
    volatile gtm_timer *const pool = (volatile gtm_timer *)(uintptr_t)TIMER_POOL;
    volatile gtm_timer *found = NULL;
    if (READ8(0x200420beu) != 1u || READ8(0x20047225u) != 1u)
        return NULL;
    for (uint32_t i = 0u; i < TIMER_COUNT; ++i) {
        const uint32_t callback = pool[i].callback;
        if (pool[i].used != 1u ||
            (callback != STOCK_POLL && callback != (uint32_t)(uintptr_t)poll_probe))
            continue;
        if (found != NULL)
            return NULL;
        found = &pool[i];
    }
    return found;
}

static bool poll_owner(const volatile gtm_timer *timer)
{
    const uint32_t address = (uint32_t)(uintptr_t)timer;
    const uint32_t handle = timer->timer;
    const uint32_t category = timer->category;
    if (timer->event != 0u || timer->period != 1u || category > 5u ||
        timer->repeat != 1u || timer->running != 1u ||
        !in_sram(handle, 44u) || READ32(handle + 0x18u) != 1u ||
        READ32(handle + 0x1cu) != 0u || READ32(handle + 0x20u) != address ||
        READ32(handle + 0x24u) != 0x08040519u)
        return false;
    const read_word queue = NATIVE(0x08036c54u, read_word);
    const uint32_t owner = queue(STOCK_POLL);
    return in_sram(owner, 4u) && queue(0x08046f2du) == owner &&
           queue(0x0817d571u) == owner &&
           queue((uint32_t)(uintptr_t)poll_probe) == owner &&
           queue(0x08040531u + 4u * category) == owner;
}

static bool stopped(void)
{
    return NATIVE(0x08082208u, read_scalar)() == 2u &&
           NATIVE(0x0808227au, read_scalar)() == 0u &&
           NATIVE(0x080a9126u, read_scalar)() == 0u &&
           NATIVE(0x0803eb66u, read_scalar)() == 1u &&
           NATIVE(0x08103f2au, read_scalar)() == 1u;
}

static bool start_permitted(void)
{
    const uint32_t battery = NATIVE(0x0809f266u, read_scalar)();
    return battery >= 25u && battery <= 100u && stopped() &&
           NATIVE(0x08103f32u, read_scalar)() == 0u &&
           NATIVE(0x0810420au, read_scalar)() == 0u &&
           NATIVE(0x08104342u, read_scalar)() == 0u &&
           READ32(0x40004c08u) == 98u;
}

static probe_context *get_context(const volatile gtm_timer *timer)
{
    const uint32_t argument = timer->argument;
    if (!in_sram(argument, sizeof(probe_context)))
        return NULL;
    probe_context *const context = (probe_context *)(uintptr_t)argument;
    return context->magic == PROBE_MAGIC &&
           context->descriptor == (uint32_t)(uintptr_t)timer ? context : NULL;
}

static probe_context *allocate_context(void)
{
    /* This image's malloc failure hook parks the task. Verify a suitable
     * free block while the stock heap's scheduler lock is held. */
    const uint32_t needed = (sizeof(probe_context) + 15u) & ~7u;
    probe_context *context = NULL;
    NATIVE(0x0804157au, void (*)(void))();
    if (READ32(HEAP_CONTROL + 8u) == HEAP_END &&
        READ32(HEAP_CONTROL + 0x0cu) >= needed + HEAP_RESERVE &&
        READ32(HEAP_CONTROL + 0x14u) == 0x80000000u) {
        uint32_t block = READ32(HEAP_CONTROL);
        for (uint32_t i = 0u; i < 128u; ++i) {
            if (block < HEAP_FIRST || block >= HEAP_END || (block & 7u) != 0u)
                break;
            const uint32_t size = READ32(block + 4u);
            const uint32_t next = READ32(block);
            if (size < 16u || size > HEAP_END - block || (size & 7u) != 0u ||
                next < block + size || next > HEAP_END || (next & 7u) != 0u)
                break;
            if (size >= needed) {
                context = NATIVE(0x0804257cu, void *(*)(size_t))(sizeof(*context));
                break;
            }
            block = next;
        }
    }
    (void)NATIVE(0x0804158au, read_scalar)();
    return context;
}

static void report_words(uint32_t *words, const probe_context *context)
{
    const rml_wifi_uart *const uart = &context->uart;
    words[0] = PROBE_MAGIC;
    words[1] = 3u;
    words[2] = context->status;
    words[3] = uart->phase;
    words[4] = uart->outcome;
    words[5] = uart->rom.phase;
    words[6] = uart->rom.security_flags;
    words[7] = uart->rom.eco_version;
    words[8] = uart->rom.flash_crypt_count;
    words[9] = (uint32_t)uart->rom.status | (uint32_t)uart->rom.error << 8;
    words[10] = uart->received;
    words[11] = context->status >= PROBE_FINISHED ? context->finished_at - context->armed_at : 0u;
    words[12] = uart->snapshot.phase;
    words[13] = uart->snapshot.uart_status;
    words[14] = uart->snapshot.rx_flags;
    words[15] = uart->snapshot.tx_flags;
    words[16] = uart->snapshot.rx_remaining;
    words[17] = uart->snapshot.tx_remaining;
    words[18] = uart->snapshot.enabled_streams;
    words[19] = uart->tx_started;
    words[20] = uart->rx_before_first_tx;
    words[21] = uart->deadline_rom_phase;
    words[22] = context->status >= PROBE_FINISHED ? uart->prefix_length : 0u;
}

static void complete(volatile gtm_timer *timer, probe_context *context,
                     uint32_t status, uint32_t now)
{
    context->finished_at = now;
    const uint32_t previous = lock();
    context->status = status;
    report_words(context->report.words, context);
    timer->callback = STOCK_POLL;
    /* The original poll ignores its arguments. This descriptor retains our
     * single result until the matched restore reinitializes the scheduler. */
    unlock(previous);
}

static void poll_probe(uint32_t event, uint32_t argument)
{
    if (event == 0u && in_sram(argument, sizeof(probe_context))) {
        probe_context *const context = (probe_context *)(uintptr_t)argument;
        const uint32_t descriptor = context->descriptor;
        if (context->magic == PROBE_MAGIC && descriptor >= TIMER_POOL &&
            descriptor < TIMER_POOL + TIMER_COUNT * sizeof(gtm_timer) &&
            (descriptor - TIMER_POOL) % sizeof(gtm_timer) == 0u) {
            volatile gtm_timer *const timer = (volatile gtm_timer *)(uintptr_t)descriptor;
            if (timer->argument == argument && timer->callback == (uint32_t)(uintptr_t)poll_probe) {
                const uint32_t now = NATIVE(0x08041650u, read_scalar)();
                if (context->status == PROBE_ARMED) {
                    const uint32_t age = now - context->armed_at;
                    if (age >= ARM_DEADLINE_MS || !stopped())
                        complete(timer, context, PROBE_REFUSED, now);
                    else if (age >= ACK_GRACE_MS && poll_owner(timer) && start_permitted() &&
                             rml_wifi_uart_begin(&context->uart, now, true))
                        context->status = PROBE_ACTIVE;
                } else if (context->status == PROBE_ACTIVE) {
                    const uint8_t phase = rml_wifi_uart_step(&context->uart, now, stopped(), context->report.prefix);
                    if (phase == RML_UART_DONE)
                        complete(timer, context, PROBE_FINISHED, now);
                    else if (phase == RML_UART_RECOVERY_REQUIRED) {
                        complete(timer, context, PROBE_RECOVERY_REQUIRED, now);
                        /* The native ordinary Main restart clears the lease
                         * and runs the stock radio initialization again. */
                        if (stopped())
                            NATIVE(0x08042880u, void (*)(void))();
                    }
                }
            }
        }
    }
    NATIVE(STOCK_POLL, void (*)(void))();
}

void rml_probe_arm(const request *frame, response reply)
{
    const uint32_t level = NATIVE(0x08031446u, read_word)(frame->link);
    volatile gtm_timer *const timer = poll_timer();
    if (level == 3u && frame->length == 0u && timer != NULL && timer->argument == 0u) {
        NATIVE(0x081a7744u, handler)(frame, reply);
        return;
    }
    if (level != 2u || frame->major != 6154u || frame->minor != 5u || frame->length != 0u ||
        timer == NULL || timer->callback != STOCK_POLL || !poll_owner(timer) || !start_permitted()) {
        reply(frame, 1u, 0u, NULL);
        return;
    }
    uint32_t previous = lock();
    if (timer->argument != 0u || timer->callback != STOCK_POLL) {
        unlock(previous);
        reply(frame, 1u, 0u, NULL);
        return;
    }
    timer->argument = CLAIM_PENDING;
    unlock(previous);
    probe_context *const context = allocate_context();
    if (!in_sram((uint32_t)(uintptr_t)context, sizeof(*context))) {
        timer->argument = 0u;
        reply(frame, 1u, 0u, NULL);
        return;
    }
    uint8_t *const bytes = (uint8_t *)context;
    for (size_t i = 0u; i < sizeof(*context); ++i)
        bytes[i] = 0u;
    context->magic = PROBE_MAGIC;
    context->descriptor = (uint32_t)(uintptr_t)timer;
    context->armed_at = NATIVE(0x08041650u, read_scalar)();
    context->status = PROBE_ARMED;
    previous = lock();
    timer->argument = (uint32_t)(uintptr_t)context;
    timer->callback = (uint32_t)(uintptr_t)poll_probe;
    unlock(previous);
    reply(frame, 0u, 0u, NULL);
}

void rml_probe_read(const request *frame, response reply)
{
    const uint32_t level = NATIVE(0x08031446u, read_word)(frame->link);
    if (level != 2u) {
        NATIVE(0x0819d3dau, handler)(frame, reply);
        return;
    }
    volatile gtm_timer *const timer = poll_timer();
    if (frame->length != 4u || frame->argument == NULL || *frame->argument != RESULT_INDEX || timer == NULL) {
        reply(frame, 1u, 0u, NULL);
        return;
    }
    const uint32_t previous = lock();
    const probe_context *const context = get_context(timer);
    uint32_t pending[REPORT_WORDS];
    const void *body = idle_report;
    uint32_t bytes = sizeof(idle_report);
    if (context != NULL && context->status >= PROBE_FINISHED) {
        body = &context->report;
        bytes += context->uart.prefix_length;
    } else if (context != NULL) {
        report_words(pending, context);
        body = pending;
    } else if (timer->argument != 0u) {
        unlock(previous);
        reply(frame, 1u, 0u, NULL);
        return;
    }
    unlock(previous);
    reply(frame, 0u, bytes, body);
}
