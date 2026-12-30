#include "epos_review.h"

uint32_t rml_epos_issues(const rml_epos_frame *f, uint32_t now, uint32_t limit) {
    if (!f || !limit || limit>=0x80000000u) return EP_UNKNOWN;
    uint32_t e=f->evidence, flags=0;
    if (e>15u || !(e&EP_ALIGNED) || !(e&EP_LOCAL_TIME) || !(e&EP_GNSS_TIME) ||
        (f->receiving!=0 && !(e&EP_CORRECTION_TIME))) flags|=EP_UNKNOWN;
    if (!f->stream) flags|=EP_BAD_STREAM;
    if (now-f->sample_ms>250u ||
        ((e&EP_LOCAL_TIME) && (f->sample_ms-f->local_ms>250u || now-f->local_ms>250u)) ||
        ((e&EP_GNSS_TIME) && (f->sample_ms-f->gnss_ms>250u || now-f->gnss_ms>250u))) flags|=EP_OLD_FIX;
    if ((e&EP_CORRECTION_TIME) && (f->sample_ms-f->correction_ms>limit || now-f->correction_ms>limit))
        flags|=EP_OLD_CORRECTION;
    if (f->receiving>1 || f->used>1 || f->stable>1 || f->local_ready>1 ||
        f->reliable>1 || f->trusted>1 || f->gps_fix>5 || f->rtk>2 || f->fx>4)
        flags|=EP_UNKNOWN;
    if (!f->receiving) flags|=EP_NO_FEED;
    if (!f->used) flags|=EP_NOT_USED;
    if (!f->stable) flags|=EP_UNSTABLE;
    if (f->gps_fix<=5 && f->gps_fix!=3) flags|=EP_NO_3D;
    if (f->rtk<2) flags|=EP_RTK_NOT_FIXED;
    if (!f->local_ready || !f->reliable || !f->trusted) flags|=EP_LOCAL_LOSS;
    if (f->fx<4 || !f->in_confirmed) flags|=EP_UNCONFIRMED;
    if (f->in_confirmed!=255u) {
        if (f->in_confirmed>1) flags|=EP_UNKNOWN;
        else if (f->fx<=4 && (f->fx==4)!=f->in_confirmed) flags|=EP_CONFLICT;
    }
    /* Distinct layers may disagree briefly. Do not infer the root cause. */
    if ((!f->receiving && (f->used==1 || f->stable==1)) ||
        (f->rtk==2 && (!f->receiving || !f->used || (f->gps_fix<=5 && f->gps_fix!=3))) ||
        (f->fx==4 && (f->rtk<2 || !f->trusted || !f->reliable))) flags|=EP_CONFLICT;
    return flags;
}

static int advances(uint32_t a, uint32_t b) {
    return a!=b && b-a<0x80000000u;
}

uint32_t rml_epos_window(const rml_epos_frame f[4], uint32_t now, uint32_t limit) {
    if (!f) return EP_INCONCLUSIVE;
    uint32_t first=0, rest=0;
    for (unsigned i=0;i<4;i++) {
        const rml_epos_frame *a=&f[i];
        uint32_t issues=rml_epos_issues(a,i==3 ? now : a->sample_ms,limit);
        if (issues & (EP_UNKNOWN|EP_OLD_FIX|EP_OLD_CORRECTION|EP_CONFLICT|EP_BAD_STREAM))
            return EP_INCONCLUSIVE;
        if (!i) { first=issues; continue; }
        const rml_epos_frame *p=&f[i-1];
        uint32_t dt=a->sample_ms-p->sample_ms;
        if (a->stream!=p->stream || a->sequence-p->sequence!=1u || dt<400u || dt>750u ||
            !advances(p->local_ms,a->local_ms) || !advances(p->gnss_ms,a->gnss_ms) ||
            (a->receiving && !advances(p->receiving ? p->correction_ms : p->sample_ms,
                                      a->correction_ms)))
            return EP_INCONCLUSIVE;
        rest|=issues;
    }
    if (rest) return EP_HELD;
    return first ? EP_SIGNAL_RECOVERED : EP_COHERENT;
}
