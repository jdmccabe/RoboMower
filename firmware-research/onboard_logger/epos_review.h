#ifndef RML_EPOS_REVIEW_H
#define RML_EPOS_REVIEW_H
#include <stdint.h>

/* Signal diagnosis only. No control action, route, clearance or error reset.
 * The time bits require independent acquisition clocks aligned to one
 * monotonic timeline. PC receipt or a fresh poll cannot set those bits. */
enum { EP_ALIGNED=1, EP_LOCAL_TIME=2, EP_GNSS_TIME=4, EP_CORRECTION_TIME=8 };
typedef struct {
    uint32_t stream, sequence, sample_ms, local_ms, gnss_ms, correction_ms, evidence;
    /* Main 112.3 fields. 255 means unavailable. No zero filling. */
    uint8_t receiving, used, stable, gps_fix, rtk, local_ready, reliable, trusted, fx;
    /* A single trusted-status log includes this boolean but may omit fx.
     * A known fx already encodes it. Missing redundant evidence is OK. */
    uint8_t in_confirmed;
} rml_epos_frame;
enum {
    EP_UNKNOWN=1, EP_NO_FEED=2, EP_NOT_USED=4, EP_UNSTABLE=8,
    EP_NO_3D=16, EP_RTK_NOT_FIXED=32, EP_LOCAL_LOSS=64,
    EP_UNCONFIRMED=128, EP_OLD_FIX=256, EP_OLD_CORRECTION=512,
    EP_CONFLICT=1024, EP_BAD_STREAM=2048
};
enum { EP_INCONCLUSIVE, EP_HELD, EP_COHERENT, EP_SIGNAL_RECOVERED };
uint32_t rml_epos_issues(const rml_epos_frame *f, uint32_t now, uint32_t correction_limit_ms);
/* One prior observation, three independent subsequent observations.
 * Signal recovery cannot imply fault clearance or authorization to move. */
uint32_t rml_epos_window(const rml_epos_frame f[4], uint32_t now, uint32_t correction_limit_ms);
#endif
