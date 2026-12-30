#include "charger_watch.h"

/* Passive RAM observer. No getter, clock, callback, scheduler or I/O.
 * Stop at the first decision and its next recorded state transition. */
void rml_charger_note(rml_charger_watch *w, uint32_t now, uint32_t event, uint32_t value) {
    if (!w || (w->flags & (HAS_NEXT | BAD_ORDER))) return;
    if ((w->flags & STARTED) && now-w->last_ms >= 0x80000000u) {
        w->flags |= BAD_ORDER;
        return;
    }
    if (w->flags & CAPTURED) {
        w->last_ms=now;
        if (event==LEAVING_TRANSITION && (value>>8)==w->leaving &&
            (value & 255u)<20u) {
            w->next=value & 255u;
            w->next_ms=now-w->decision_ms;
            w->flags |= HAS_NEXT;
        } else if (event==LEAVING_TRANSITION || event==CONNECTION_REPORT) {
            w->flags |= BAD_ORDER;
        }
        return;
    }
    w->flags |= STARTED;
    w->last_ms=now;
    if (event==PROXY_LOST || event==PROXY_READY) {
        uint32_t ready=event==PROXY_READY ? READY : 0u;
        if (!(w->flags & SEEN_PROXY) || (w->flags & READY)!=ready) {
            w->proxy_ms=now;
            w->flags=(w->flags & ~(uint32_t)READY) | SEEN_PROXY | ready | INVALIDATED;
        }
    } else if (event==LEAVING_TRANSITION && (value>>8)<20u && (value & 255u)<20u) {
        return; /* Earlier transitions do not belong to a future decision. */
    } else if (event==POWER_CHANGE && value<=1u) {
        w->power=value;
        w->power_ms=now;
        w->flags |= SEEN_POWER;
    } else if (event==STATUS_REPLY) {
        /* Only for a successful Charger.GetStatus input. Receipt age
         * cannot establish sensor acquisition age or current contact. */
        w->reply_power=value & 1u;
        w->reply_ms=now;
        w->flags |= SEEN_REPLY;
        if (w->flags & READY) w->flags &= ~(uint32_t)INVALIDATED;
    } else if (event==FALLBACK_WRITE) {
        w->fallback_ms=now;
        w->flags |= SEEN_FALLBACK | INVALIDATED;
    } else if (event==CONNECTION_REPORT && value<20u) {
        w->flags |= CAPTURED;
        w->leaving=value;
        w->decision_ms=now;
        /* Constant work regardless of which inputs were available. */
        w->proxy_ms=now-w->proxy_ms;
        w->power_ms=now-w->power_ms;
        w->reply_ms=now-w->reply_ms;
        w->fallback_ms=now-w->fallback_ms;
    } else {
        w->flags |= BAD_ORDER;
    }
}
