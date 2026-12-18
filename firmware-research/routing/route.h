/* Shared C11 route policy. The host provides validated paths and sensor
 * observations. This library has no board I/O and grants no motion authority. */
#ifndef RM_ROUTE_H
#define RM_ROUTE_H
#include <stdint.h>

enum { RM_NEW=1, RM_NO_TILT=2, RM_NO_DIRECTION=4, RM_ESTIMATE=8,
       RM_TRANSIT=16, RM_DOCK=32, RM_CLEANUP=64, RM_HOME=128, RM_MISSION=256, RM_PATH_START=512 };
typedef struct {
    int32_t x, y, end_x, end_y;
    uint32_t length;
    int16_t heading, slope, roll, pitch, turn;
    uint16_t cruise;
    uint32_t flags;
} rm_leg;
typedef struct {
    int32_t x,y,origin_x,origin_y;
    uint32_t phase;
    int16_t heading;
} rm_cursor;
typedef struct { int32_t x,y,end_x,end_y; uint32_t index; } rm_pass;
typedef struct { int32_t x,y; } rm_point;
typedef struct { uint32_t speed, pivot_ms, travel_ms, cutting; int32_t turn; } rm_step;

/* Order up to 128 clipped passes in place. High bit marks reverse travel. */
unsigned rm_order(rm_point *at, rm_pass *passes, unsigned count);
/* Consume one continuous leg. A zero result invalidates the entire plan. */
int rm_advance(rm_cursor *cursor, const rm_leg *leg, rm_step *step);
int rm_at_home(const rm_cursor *cursor);
#endif
