#include "return_review.h"

/* Standalone offline diagnostic. The return review is read-only input.
 * No output here is a return request, a retry, or permission to move. */
enum { DW_NONE, DW_WATCH, DW_HELP, DW_URGENT, DW_CRITICAL };
enum { DW_UNKNOWN = 16, DW_CHARGING = 32 };

typedef struct {
    uint32_t stream, sequence, source_ms;
    /* synced requires a verified common acquisition clock for all inputs.
     * Unknown flags are 255. Never set synced from cloud or polling time. */
    uint8_t percent, in_station, charging, raw, synced, searching;
} dock_report;

/* Zero at startup. A new stream breaks confirmation, not an active alert. */
typedef struct {
    uint32_t stream, sequence, source_ms, consecutive, level;
} dock_watch;

uint32_t rml_dock_watch(dock_watch *w, const dock_report *r,
                        uint32_t now_ms, uint32_t review) {
    if (!w) return DW_UNKNOWN;
    if (!r) {
        w->consecutive=0;
        return w->level | DW_UNKNOWN;
    }
    const uint32_t dt=r->source_ms-w->source_ms;
    const uint32_t step=r->sequence-w->sequence;
    const int same=r->stream==w->stream;
    const int fresh=r->synced==1 && r->stream && now_ms-r->source_ms<=250u &&
        (!same || (dt && dt<0x80000000u && step && step<0x80000000u));
    const int coherent=fresh && r->percent<=100 && r->in_station<=1 &&
        r->charging<=1 && r->raw==r->charging && (!r->charging || r->in_station);
    if (coherent && r->charging && !r->searching &&
        (review==RR_HOLD || review==RR_CHARGING)) {
        if (!same || step!=1 || dt<400u || dt>750u) w->consecutive=0;
        if (w->consecutive<3) ++w->consecutive;
    } else w->consecutive=0;
    if (fresh) {
        w->stream=r->stream;
        w->sequence=r->sequence;
        w->source_ms=r->source_ms;
    }
    if (w->consecutive==3) {
        w->level=DW_NONE;
        return DW_CHARGING;
    }

    /* Unverified reports can raise a provisional warning but never dismiss
     * one. Losing an input must not silence an existing request for help. */
    const int blocked=review==RR_HOLD || review>=RR_CHARGING ||
        r->searching!=0 || !coherent;
    uint32_t level=DW_NONE;
    if (r->percent<=5) level=DW_CRITICAL;
    else if (r->percent<=10) level=DW_URGENT;
    else if (review==RR_ASSIST || (blocked && r->percent<=20)) level=DW_HELP;
    else if (review==RR_HOME_DUE || r->percent<=20) level=DW_WATCH;
    /* A retained peak above the current reading is historical. */
    if (level<w->level) return w->level | DW_UNKNOWN;
    w->level=level;
    const int uncertain=!coherent || review>=RR_CHARGING || r->searching>1 || r->charging;
    return level | (uncertain ? DW_UNKNOWN : 0u);
}
