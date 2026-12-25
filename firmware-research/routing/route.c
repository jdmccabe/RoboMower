#include "route.h"

static int magnitude(int a) { return a < 0 ? -a : a; }

static uint64_t distance2(rm_point p,int32_t x,int32_t y) {
    int64_t dx=(int64_t)p.x-x, dy=(int64_t)p.y-y;
    uint64_t x2=(uint64_t)dx*dx, y2=(uint64_t)dy*dy;
    return UINT64_MAX-x2<y2 ? UINT64_MAX : x2+y2;
}

unsigned rm_order(rm_point *at, rm_pass *passes, unsigned count) {
    if (!at || !passes || !count || count>128) return 0;
    for (unsigned i=0; i<count; ++i) {
        uint64_t best=UINT64_MAX;
        unsigned chosen=i, reverse=0;
        for (unsigned j=i; j<count; ++j) {
            rm_pass p=passes[j];
            uint64_t a=distance2(*at,p.x,p.y), b=distance2(*at,p.end_x,p.end_y);
            if (a<best) { best=a; chosen=j; reverse=0; }
            if (b<best) { best=b; chosen=j; reverse=1; }
        }
        rm_pass p=passes[chosen];
        passes[chosen]=passes[i];
        passes[i]=p;
        if (reverse) passes[i].index |= 0x80000000u;
        at->x=reverse?p.x:p.end_x;
        at->y=reverse?p.y:p.end_y;
    }
    return count;
}

_Static_assert(sizeof(rm_candidate)==28 && sizeof(rm_origin)==12, "rank ABI");

/* Cheap octant interpolation is only used to compare candidate transitions.
 * The actual heading and time are evaluated on every routed leg below. */
static int bearing(int dx, int dy) {
    int x=magnitude(dx), y=magnitude(dy);
    if (!x && !y) return 0;
    int angle=x>y ? 90-45*y/x : 45*x/y;
    if (dy<0) angle=180-angle;
    return dx<0 ? -angle : angle;
}

static unsigned pivot(int delta, unsigned grade) {
    unsigned angle=magnitude((delta+900)%360-180);
    unsigned cost=grade==255 ? 110 : grade>=10 ? 750 : 70;
    return (angle*cost)/90 + (angle>=30 ? cost/2 : 0);
}

static unsigned transition(const rm_origin *cur,const rm_candidate *p,int rev) {
    int x=(rev?p->line.end_x:p->line.x)-cur->at.x;
    int y=(rev?p->line.end_y:p->line.y)-cur->at.y;
    int next=rev?p->out_heading+180:p->in_heading;
    unsigned grade=rev?p->out_grade:p->in_grade;
    if (!x && !y) return pivot(next-cur->heading,grade);
    int angle=bearing(x,y), ax=magnitude(x), ay=magnitude(y);
    unsigned length=ax>ay ? ax+ay*3/8 : ay+ax*3/8;
    return length+pivot(angle-cur->heading,cur->grade)+pivot(next-angle,grade);
}

static int in_map(int32_t x,int32_t y) {
    return x>=-10000000 && x<=10000000 && y>=-10000000 && y<=10000000;
}

unsigned rm_rank(rm_origin *cur, rm_candidate *passes, unsigned count) {
    if (!cur || !passes || !count || count>128 || !in_map(cur->at.x,cur->at.y)) return 0;
    for (unsigned i=0;i<count;++i) {
        rm_pass *p=&passes[i].line;
        if (!in_map(p->x,p->y) || !in_map(p->end_x,p->end_y)) return 0;
    }
    for (unsigned i=0;i<count;++i) {
        unsigned best=UINT32_MAX, chosen=i, rank=UINT16_MAX, reverse=0;
        for (unsigned j=i;j<count;++j) {
            const rm_candidate *p=&passes[j];
            if (p->rank>rank) continue;
            unsigned a=transition(cur,p,0), b=transition(cur,p,1);
            unsigned cost=a<b?a:b;
            if (p->rank<rank || cost<best) {
                best=cost; rank=p->rank; chosen=j; reverse=b<a;
            }
        }
        rm_candidate p=passes[chosen];
        passes[chosen]=passes[i];
        passes[i]=p;
        if (reverse) passes[i].line.index|=0x80000000u;
        cur->at.x=reverse?p.line.x:p.line.end_x;
        cur->at.y=reverse?p.line.y:p.line.end_y;
        cur->heading=reverse?p.in_heading+180:p.out_heading;
        cur->grade=reverse?p.in_grade:p.out_grade;
    }
    return count;
}

/* Reserve part of the available grip for speed-dependent wheel demand.
 * Solve for the highest feasible command in a bounded integer search.
 * Ratios are assumptions for a virtual drive, not measured tire constants. */
static unsigned limit_rate(unsigned requested,unsigned minimum,unsigned load,
                           unsigned dynamic,unsigned reference,unsigned mu) {
    unsigned target=mu*84/100;
    unsigned lo=minimum, hi=requested;
    /* At crawl, retain at least 2% headroom. Above 98% demand the
     * ground model loses over 73% of wheel motion. Compare in fiftieths
     * to preserve fractional demand without a 64-bit product. */
    unsigned ref2=reference*reference;
    unsigned extra=(50*dynamic*minimum*minimum+ref2-1)/ref2;
    if (50*load+extra>49*mu) return 0;
    if (load>=target) return minimum;
    while (lo<hi) {
        unsigned mid=(lo+hi+1)/2;
        if (dynamic*mid*mid <= (target-load)*reference*reference) lo=mid;
        else hi=mid-1;
    }
    return lo;
}

int rm_limit_grip(const rm_grip_input *in, rm_grip_output *out) {
    if (!in || !out || in->speed<50 || in->speed>800 || in->turn>1800 ||
        in->grip<100 || in->grip>1000) return 0;
    unsigned scrub=(210*(in->turn>900?900:in->turn)+899)/900;
    out->yaw_rate=in->turn ? limit_rate(600,120,in->pivot_load,scrub,600,in->grip) : 600;
    out->speed=limit_rate(in->speed,50,in->drive_load,60,300,in->grip);
    return 1;
}

enum { COLD, LEAVING, OUT, WORK, RETURNING, ARRIVING };
int rm_at_home(const rm_cursor *c) {
    return c && c->phase==ARRIVING && c->x==c->origin_x && c->y==c->origin_y;
}

int rm_advance(rm_cursor *c, const rm_leg *p, rm_step *s) {
    if (!p || !c || !s || !p->length || p->length>1500 || p->cruise<100 || p->cruise>800) return 0;
    unsigned f=p->flags;
    /* Backing is restricted to blade-off transfers away from the dock rail. */
    if ((f&RM_BACKING) && (!(f&RM_TRANSIT) || (f&RM_DOCK) || !(f&RM_MISSION))) return 0;
    if (p->heading < -1800 || p->heading > 1800 || (c->phase && !(f&RM_MISSION))) return 0;
    if (p->x==p->end_x && p->y==p->end_y) return 0;
    int turn=p->turn;
    if (f & RM_MISSION) {
        const unsigned transit=f&RM_TRANSIT, dock=f&RM_DOCK, home=f&RM_HOME;
        if ((dock || home) && !transit) return 0;
        if (transit && (f&RM_CLEANUP)) return 0;
        if (!c->phase) {
            if (!(f&RM_NEW) || !dock || home) return 0;
            c->origin_x=p->x; c->origin_y=p->y;
            turn=0;
        } else {
            if ((f&RM_NEW) || c->x!=p->x || c->y!=p->y || rm_at_home(c)) return 0;
            turn=(p->heading-c->heading+5400)%3600-1800;
        }
        if (home) {
            if (c->phase<WORK || (!dock && c->phase==ARRIVING)) return 0;
            c->phase=dock?ARRIVING:RETURNING;
        } else if (c->phase>=RETURNING) return 0;
        else if (dock) {
            if (c->phase>LEAVING) return 0;
            c->phase=LEAVING;
        } else if (!transit) c->phase=WORK;
        else if (c->phase<WORK) c->phase=OUT;
        c->heading=p->heading;
        c->x=p->end_x; c->y=p->end_y;
    }
    unsigned speed=p->cruise;
    if (!(f&RM_NO_TILT)) {
        unsigned load=(f&RM_NO_DIRECTION)?magnitude(p->slope):
                      magnitude(p->roll)+magnitude(p->pitch)/2;
        if (load>200) load=200;
        speed=speed*(400-load)/400;
    }
    if ((magnitude(turn)>50 || (f&RM_DOCK)) && speed>200) speed=200;
    if ((f&RM_BACKING) && speed>150) speed=150;
    s->speed=speed;
    s->turn=turn;
    s->pivot_ms=(magnitude(turn)*1000u+599u)/600u;
    s->travel_ms=(p->length*1000u+speed-1u)/speed;
    s->cutting=!(f&RM_TRANSIT);
    return 1;
}
