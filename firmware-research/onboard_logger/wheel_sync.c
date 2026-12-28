#include "wheel_sync.h"

/* Research limits for a 100 ms source. Unsigned subtraction handles wraps.
 * Rates and alignment limits require calibration before any vehicle use. */
enum { MAX_GAP=250, MAX_SKEW=25, MAX_CLOCK_ERROR=5 };

static int wheel(const rml_timed_motion f[3], int right, int16_t *result, uint16_t *span) {
    uint32_t t[3];
    int32_t v[3];
    for (unsigned i=0; i<3; i++) {
        t[i]=right ? f[i].right_ms : f[i].left_ms;
        v[i]=right ? f[i].right_mm_s : f[i].left_mm_s;
        if (v[i]<-1500 || v[i]>1500) return RML_INVALID;
        if (t[i]-f[i].imu_ms>MAX_SKEW && f[i].imu_ms-t[i]>MAX_SKEW) return RML_SKEW;
        if (i && (t[i]==t[i-1] || t[i]-t[i-1]>MAX_GAP)) return RML_GAP;
    }
    const uint32_t at=f[1].imu_ms;
    const unsigned lo=(at-t[1]<=MAX_SKEW) ? 1u : 0u;
    const uint32_t dt=t[lo+1]-t[lo], offset=at-t[lo];
    if (offset>dt) return RML_SKEW;
    if (offset && offset<dt && dt>*span) *span=(uint16_t)dt;
    /* Bounded by 1500 * 250. Round signed values symmetrically. */
    const int32_t total=v[lo]*(int32_t)(dt-offset)+v[lo+1]*(int32_t)offset;
    const int32_t half=(int32_t)dt/2;
    *result=(int16_t)((total+(total<0 ? -half : half))/(int32_t)dt);
    return RML_ALIGN_OK;
}

int rml_align_motion(const rml_timed_motion f[3], rml_aligned_motion *out) {
    if (!f || !out || !f[0].session) return RML_INVALID;
    for (unsigned i=0; i<3; i++) {
        if (f[i].quality!=(RML_SOURCE_TIMES|RML_IMU_VALID|RML_WHEELS_VALID)
            || f[i].yaw_tenths < -3600 || f[i].yaw_tenths>3600) return RML_INVALID;
        if (!i) continue;
        if (f[i].session!=f[0].session || f[i].sequence-f[i-1].sequence!=1u) return RML_BREAK;
        const uint32_t dt=f[i].imu_ms-f[i-1].imu_ms;
        const uint32_t raw=(uint16_t)(f[i].imu_raw_ms-f[i-1].imu_raw_ms);
        if (!dt || dt>MAX_GAP || !raw || raw>MAX_GAP) return RML_GAP;
        if (raw>dt+MAX_CLOCK_ERROR || dt>raw+MAX_CLOCK_ERROR) return RML_SKEW;
    }
    int16_t left,right;
    uint16_t span=0;
    int rc=wheel(f,0,&left,&span);
    if (rc) return rc;
    rc=wheel(f,1,&right,&span);
    if (rc) return rc;
    out->session=f[1].session;
    out->sequence=f[1].sequence;
    out->ms=f[1].imu_ms;
    out->yaw_tenths=f[1].yaw_tenths;
    out->left_mm_s=left;
    out->right_mm_s=right;
    out->max_bracket_ms=span;
    return RML_ALIGN_OK;
}
