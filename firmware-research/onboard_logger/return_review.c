#include "return_review.h"

/* No command output. The emulator consumes HOME_DUE once per trip. A
 * missing/uncertain trip record never defaults to IDLE. Thresholds are
 * assumptions to challenge in the lab, not a measured battery model. */
uint32_t rml_return_review(const rml_return_sample s[5], uint32_t now_ms,
                           uint32_t previous) {
    if (!s || now_ms-s[4].source_ms>250u) return RR_HOLD;
    if (previous!=RR_IDLE && previous!=RR_SENT && previous!=RR_CHARGE_CONFIRMED) return RR_HOLD;
    for (unsigned i=0;i<5;i++) {
        const rml_return_sample *a=&s[i];
        if (a->error || a->native_blocks || a->evidence!=RR_REQUIRED ||
            !a->stream || a->stream!=s[0].stream || a->available>1000u ||
            !a->home_cost || a->home_cost>1000u) return RR_HOLD;
        if (i) {
            uint32_t dt=a->source_ms-s[i-1].source_ms;
            if (a->sequence-s[i-1].sequence!=1u || dt<400u || dt>750u) return RR_HOLD;
        }
    }
    if (s[4].source_ms-s[0].source_ms<2000u) return RR_HOLD;
    if (previous==RR_CHARGE_CONFIRMED) return RR_CHARGING;
    /* Keep 8% after charging contact. Start review at least 2 percentage
     * points earlier, or at 20% on shorter routes. Never spend the reserve
     * just because the warning arrived late. */
    const uint32_t available=s[4].available, required=s[4].home_cost+80u;
    if (available<required) return RR_ASSIST;
    if (previous==RR_SENT) return RR_MONITOR;
    if (available<=200u || available<=required+20u) return RR_HOME_DUE;
    return RR_WAIT;
}
