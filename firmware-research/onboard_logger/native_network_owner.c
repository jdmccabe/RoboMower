/* Fixed Main112.3 connection owner. Offline candidate; not yet installed.
 * No writable static state, new task, settings write, PIN or motion API.
 * The existing backend's three native lease slots hold the only owner token.
 */
#include <stdint.h>

#define OWNER UINT32_C(0x4c474338)
#define BACKEND 1u
#define SOCKET 1u
#define PORT 59747u
#define API(address, signature) ((signature)(uintptr_t)((address) | 1u))

typedef uint32_t (*one_fn)(uint32_t);
typedef uint32_t (*two_fn)(uint32_t, uint32_t);
typedef uint32_t (*three_fn)(uint32_t, uint32_t, uint32_t);
typedef void (*event_fn)(uint32_t, uint32_t);

static const char host[100] = "192.168.50.10";
static volatile uint32_t *const backend = (volatile uint32_t *)(uintptr_t)0xc0000190u;

void mlog_network_event(uint32_t event, uint32_t socket);

static uint32_t state(void)
{
    return API(0x0806f266u, one_fn)(BACKEND);
}

static uint32_t network_state(void)
{
    return API(0x0808738au, one_fn)(SOCKET);
}

static uint32_t owns(void)
{
    return backend[6] == OWNER || backend[7] == OWNER || backend[8] == OWNER;
}

static uint32_t unowned(void)
{
    return (backend[6] | backend[7] | backend[8]) == 0u;
}

static void callback(uint32_t own)
{
    uint32_t address = own ? (uint32_t)(uintptr_t)mlog_network_event : 0x080712e9u;
    (void)API(0x0808734au, two_fn)(SOCKET, address);
}

static void release(void)
{
    if (!owns()) return;
    (void)API(0x0806f0a6u, two_fn)(BACKEND, OWNER);
    callback(0u);
    /* A failed raw connect may leave the normal backend in state1, whose
     * timer we paused. Restore exactly its native5-second timer schedule.
     * Other states retain their own native entry/exit timer handling. */
    if (state() == 1u)
        (void)API(0x0803695cu, three_fn)(backend[5], 5000u, 1u);
}

static uint32_t target_matches(void)
{
    volatile uint8_t *context = (volatile uint8_t *)(uintptr_t)
        API(0x08087ea8u, one_fn)(SOCKET);
    if (!context || !context[4] || context[0xdb]) return 0u;
    uint32_t port = (uint32_t)context[0x34] | ((uint32_t)context[0x35] << 8);
    if (port != PORT) return 0u;
    for (uint32_t i = 0; i < sizeof("192.168.50.10"); ++i)
        if (context[0x36u + i] != (uint8_t)host[i]) return 0u;
    return 1u;
}

void mlog_network_event(uint32_t event, uint32_t socket)
{
    if (socket != SOCKET || !owns()) {
        API(0x080712e8u, event_fn)(event, socket);
        return;
    }
    uint32_t current = network_state();
    if (current == 0u || current == 3u || !target_matches()) {
        release();
        API(0x080712e8u, event_fn)(event, socket);
        return;
    }
    if (current == 2u && state() == 1u) {
        /* The socket is already connected to the PC. Native Backend adopts
         * it instead of reading or changing its configured vendor host. */
        if (!API(0x0806f044u, two_fn)(BACKEND, OWNER)) {
            release();
            return;
        }
        /* Adoption installs the normal callback synchronously. Multiplex it
         * so a later close releases only this lease before any retry. */
        callback(1u);
        return;
    }
    API(0x080712e8u, event_fn)(event, socket);
}

void mlog_network_tick(uint32_t cycle)
{
    if (!cycle || cycle % 12u) return;
    if (owns()) {
        /* Bounded fallback if a close/failure notification was lost. Never
         * reissue a connect in the same period as this cleanup. */
        if (network_state() != 2u) release();
        return;
    }
    if (!unowned() || state() != 1u || network_state() != 0u) return;
    if (API(0x0808738au, one_fn)(4u) != 0u) return;
    if (API(0x0803eb66u, one_fn)(0u) != 1u) return;
    if (!API(0x080872fcu, one_fn)(0u) || API(0x0810420au, one_fn)(0u)) return;
    volatile uint8_t *context = (volatile uint8_t *)(uintptr_t)
        API(0x08087ea8u, one_fn)(SOCKET);
    if (!context || !context[4] || context[0xdb]) return;
    /* Pause only Robotics' idle-state timer while its raw socket connects.
     * The owner token prevents an unrelated FOTA lease release closing it. */
    (void)API(0x08036970u, one_fn)(backend[5]);
    if (!API(0x080718e0u, two_fn)((uint32_t)(uintptr_t)backend, OWNER)) {
        (void)API(0x0803695cu, three_fn)(backend[5], 5000u, 1u);
        return;
    }
    callback(1u);
    if (!API(0x0808730cu, three_fn)(SOCKET, (uint32_t)(uintptr_t)host, PORT))
        release();
}
