#include "charger_watch.h"

/* Standalone diagnostic only. No value from this function is a contact
 * indication, safety gate, acknowledgement or request to a controller. */
enum review_result {
    UNKNOWN_INPUT, UNKNOWN_PROXY, UNKNOWN_SOURCE, UNKNOWN_TIME,
    UNKNOWN_CONFLICT, REPORTED_POWER_ABSENT, REPORTED_POWER_PRESENT
};

/* A caller must prove that the cache pair and the last reply refer to
 * the same decision instant. The acquisition timestamp must belong to
 * that reply in the same boot/clock. The archived log lacks both proofs.
 * Never substitute a status notification or harness timestamp. */
typedef struct {
    uint32_t coherent, timed, source_ms, status_word, power_flag;
} charger_evidence;

uint32_t rml_charger_review(const rml_charger_watch *w, const charger_evidence *e,
                            uint32_t sample_ms, uint32_t max_age_ms) {
    if (!w || !e || !max_age_ms || max_age_ms>=0x80000000u ||
        (w->flags & ~(uint32_t)(STARTED|SEEN_PROXY|READY|SEEN_POWER|SEEN_REPLY|
                                INVALIDATED|SEEN_FALLBACK|CAPTURED|HAS_NEXT)) ||
        !(w->flags & STARTED) || e->power_flag>1u || w->reply_power>1u ||
        ((w->flags & HAS_NEXT) && !(w->flags & CAPTURED))) return UNKNOWN_INPUT;
    if (!(w->flags & SEEN_PROXY) || !(w->flags & READY) ||
        (w->flags & INVALIDATED)) return UNKNOWN_PROXY;
    if (!(w->flags & SEEN_REPLY) || e->coherent!=1u || e->timed!=1u)
        return UNKNOWN_SOURCE;
    /* Captured ages are frozen at the event. Never re-date that evidence
     * using a later review time. Before capture the fields are raw ticks. */
    uint32_t age=sample_ms-e->source_ms;
    uint32_t receipt_age=sample_ms-w->reply_ms;
    uint32_t ready_age=sample_ms-w->proxy_ms;
    uint32_t fallback_age=sample_ms-w->fallback_ms;
    if (w->flags & CAPTURED) {
        if (sample_ms!=w->decision_ms) return UNKNOWN_TIME;
        receipt_age=w->reply_ms;
        ready_age=w->proxy_ms;
        fallback_age=w->fallback_ms;
    } else if (sample_ms-w->last_ms>=0x80000000u) return UNKNOWN_TIME;
    if (age>max_age_ms || receipt_age>age || ready_age>=0x80000000u ||
        age>=ready_age || ((w->flags & SEEN_FALLBACK) &&
        (fallback_age>=0x80000000u || age>=fallback_age))) return UNKNOWN_TIME;
    if ((e->status_word & 1u)!=w->reply_power || e->power_flag!=w->reply_power ||
        ((w->flags & CAPTURED) && !w->reply_power)) return UNKNOWN_CONFLICT;
    return w->reply_power ? REPORTED_POWER_PRESENT : REPORTED_POWER_ABSENT;
}
