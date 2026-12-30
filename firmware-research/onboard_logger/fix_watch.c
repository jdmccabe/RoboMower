#include "fix_watch.h"

/* Use unsigned differences to handle arbitrary signed map coordinates. */
static uint32_t gap(int32_t a, int32_t b) {
    return a >= b ? (uint32_t)a-(uint32_t)b : (uint32_t)b-(uint32_t)a;
}

static int precise(const rml_fix_sample *s) {
    return s->xy_error_mm && s->xy_error_mm <= 50 &&
           s->heading_error_tenths && s->heading_error_tenths <= 30 &&
           s->heading_tenths >= -3600 && s->heading_tenths <= 3600;
}

static int consistent(const rml_fix_sample *a, const rml_fix_sample *b) {
    uint32_t dx=gap(a->x_mm,b->x_mm), dy=gap(a->y_mm,b->y_mm);
    uint32_t limit=a->xy_error_mm+b->xy_error_mm;
    uint32_t angle=gap(a->heading_tenths,b->heading_tenths)%3600u;
    if (angle>1800u) angle=3600u-angle;
    /* Bound both components to 100 mm before squaring. */
    return dx<=limit && dy<=limit && dx*dx+dy*dy<=limit*limit &&
           angle<=a->heading_error_tenths+b->heading_error_tenths;
}

uint32_t rml_fix_issues(const rml_fix_sample s[3], uint32_t now_ms) {
    if (!s) return WATCH_UNKNOWN;
    const uint32_t signal=FIX_READY|FIX_RELIABLE|FIX_TRUSTED|FIX_SENSOR_OK;
    uint32_t issues=0;
    if (now_ms-s[2].source_ms>250u) issues|=WATCH_TIME;
    for (unsigned i=0;i<3;i++) {
        const rml_fix_sample *a=&s[i];
        const uint32_t f=a->evidence;
        if (!(f&FIX_COMPLETE) || f>511u) issues|=WATCH_UNKNOWN;
        if (!a->stream || a->stream!=s[0].stream ||
            (i && a->sequence-s[i-1].sequence!=1u)) issues|=WATCH_STREAM;
        if (!(f&FIX_SOURCE_TIME)) issues|=WATCH_TIME;
        if (i) {
            uint32_t dt=a->source_ms-s[i-1].source_ms;
            if (dt<400u || dt>750u) issues|=WATCH_TIME;
        }
        if ((f&signal)!=signal) issues|=WATCH_SIGNAL;
        if (!(f&FIX_WHEELS_STILL)) issues|=WATCH_UNKNOWN;
        if (a->speed_mm_s || a->blade_rpm) issues|=WATCH_MOVING;
        if (a->fault) issues|=WATCH_FAULT;
        /* Outside the wheel experiment's 30 degree range. Diagnostic
         * only. Never infer a cleared lift or tilt interlock from angles. */
        if (gap(a->pitch_tenths,0)>300u || gap(a->roll_tenths,0)>300u)
            issues|=WATCH_ATTITUDE;
        if (!(f&FIX_INSIDE)) issues|=WATCH_BOUNDARY;
        if (!(f&FIX_INTERLOCKS_CLEAR)) issues|=WATCH_INTERLOCK;
        if (!precise(a)) { issues|=WATCH_ACCURACY; continue; }
        for (unsigned j=0;j<i;j++) {
            if (precise(&s[j]) && !consistent(a,&s[j])) issues|=WATCH_CONFLICT;
        }
    }
    return issues;
}

uint32_t rml_gate_observation(const uint8_t *f, uint32_t length) {
    if (!f || length!=45u) return GATE_UNVERIFIED|GATE_INVALID;
    for (unsigned i=0;i<length;i++)
        if (f[i]>1u) return GATE_UNVERIFIED|GATE_INVALID;
    const uint8_t *wheel=f+5, *blade=wheel+14, *wa=blade+18, *ba=wa+3;
    /* Common prefix of wheel and blade detail reports. */
    enum { STOP=1, ACK=5, OUTSIDE=7, TILT_FAILURE=8, INVERTED=9 };
    uint32_t flags=GATE_UNVERIFIED;
    if (f[0] || wheel[STOP] || blade[STOP]) flags|=GATE_STOP;
    if (wheel[ACK] || blade[ACK] || wa[0] || ba[0]) flags|=GATE_ACK;
    if (blade[11]) flags|=GATE_LIFT;
    if (blade[12] || wheel[INVERTED] || blade[INVERTED]) flags|=GATE_TILT;
    if (blade[13]) flags|=GATE_COLLISION;
    if (wa[1] || wa[2] || ba[1] || ba[2] || ba[3] || ba[4]) flags|=GATE_RECORDED_HAZARD;
    if (wheel[OUTSIDE] || blade[OUTSIDE]) flags|=GATE_OUTSIDE;
    if (wheel[TILT_FAILURE] || blade[TILT_FAILURE] || wheel[11] || blade[16])
        flags|=GATE_SENSOR_FAULT;
    if (!f[1]) flags|=GATE_WHEEL_BLOCK;
    if (!f[2]) flags|=GATE_BLADE_BLOCK;
    for (unsigned i=0;i<14;i++) if (wheel[i]) flags|=GATE_WHEEL_BLOCK;
    for (unsigned i=0;i<18;i++) if (blade[i]) flags|=GATE_BLADE_BLOCK;
    if (f[0]!=wheel[STOP] || f[0]!=blade[STOP] || wheel[ACK]!=wa[0] || blade[ACK]!=ba[0] ||
        (f[1] && (flags&GATE_WHEEL_BLOCK)) || (f[2] && (flags&GATE_BLADE_BLOCK)))
        flags|=GATE_INCONSISTENT;
    return flags;
}
