#ifndef RML_CHARGER_WATCH_H
#define RML_CHARGER_WATCH_H
#include <stdint.h>

/* Normalized observations, never protocol IDs. One serialized stream per
 * boot. All times are on the same observation clock, including replay. */
enum watch_event {
    PROXY_LOST=1, PROXY_READY, POWER_CHANGE, STATUS_REPLY,
    FALLBACK_WRITE, CONNECTION_REPORT, LEAVING_TRANSITION
};
enum watch_flags {
    SEEN_PROXY=1, READY=2, SEEN_POWER=4, SEEN_REPLY=8, INVALIDATED=16,
    SEEN_FALLBACK=32, CAPTURED=64, HAS_NEXT=128, BAD_ORDER=256, STARTED=512
};
/* Zero before use. At capture the timestamp fields hold elapsed ms.
 * Missing values have no meaning without their corresponding SEEN flag.
 * No field indicates physical dock contact, STOP or permission to move. */
typedef struct {
    uint32_t flags, last_ms, proxy_ms, power_ms, reply_ms;
    uint32_t power, reply_power, fallback_ms, decision_ms, leaving, next, next_ms;
} rml_charger_watch;
void rml_charger_note(rml_charger_watch *w, uint32_t now, uint32_t event, uint32_t value);
#endif
