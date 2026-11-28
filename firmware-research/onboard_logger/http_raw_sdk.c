/* Guarded data-only SDK access. No TCP open, backend adoption, TLS setting,
 * authentication, management protocol, heap, timer or writable static state. */
#include "http_raw_sdk.h"
#include <stddef.h>
#define API(a,t) ((t)(uintptr_t)((a)|1u))
#define REGISTRY 0x20038960u
#define LINKS 0x200383b8u

typedef uint32_t (*one)(uint32_t);
typedef uint32_t (*two)(uint32_t,uint32_t);
typedef uint32_t (*three)(uint32_t,uint32_t,uint32_t);
typedef uint32_t (*four)(uint32_t,uint32_t,uint32_t,uint32_t);
typedef uint32_t (*six)(uint32_t,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t);
typedef struct { uint8_t protocol,pad[3];uint32_t callback; } registration;
typedef struct { uint32_t type,link;uint8_t linked,pad[3]; } header;
_Static_assert(sizeof(registration)==8u && sizeof(header)==12u,"Pinned SDK layout");
static uint32_t address(const void *p){return (uint32_t)(uintptr_t)p;}
static uint32_t code(uint32_t cb){return (cb&1u) && cb>=0x08020001u && cb<0x08200000u;}
static uint32_t registered(uint32_t cb)
{
    const volatile registration *slots=(const volatile registration *)(uintptr_t)REGISTRY;
    uint32_t matches=0u;
    for(uint32_t i=0;i<3u;++i)if(slots[i].protocol==2u && slots[i].callback) {
        if(slots[i].callback!=cb)return 0u;
        ++matches;
    }
    return matches==1u;
}
static uint8_t *owned(uint32_t link,uint32_t cb)
{
    if(!code(cb) || !registered(cb))return NULL;
    uint32_t entry=API(0x08035fdcu,two)(LINKS,link);
    if(!entry || *(volatile uint32_t *)(uintptr_t)(entry+24u)!=cb)return NULL;
    return (uint8_t *)(uintptr_t)entry;
}
int rmlr_register(uint32_t cb)
{
    if(!code(cb))return 0;
    API(0x0804157au,void (*)(void))();
    const volatile registration *slots=(const volatile registration *)(uintptr_t)REGISTRY;
    uint32_t free=0u,raw=0u,foreign=0u;
    for(uint32_t i=0;i<3u;++i) {
        if(!slots[i].callback)free=1u;
        else if(slots[i].protocol==2u){++raw;if(slots[i].callback!=cb)foreign=1u;}
    }
    if(!raw && free)API(0x0803a2a2u,void (*)(uint32_t,uint32_t))(2u,cb);
    uint32_t okay=!foreign && registered(cb);
    (void)API(0x0804158au,one)(0u);return (int)okay;
}
int rmlr_select(uint32_t link,uint32_t cb)
{
    uint8_t *entry=owned(link,cb);
    if(!entry || *(volatile uint32_t *)(const void *)(entry+12u)==UINT32_MAX)return 0;
    /* Local protocol assignment only. Never send protocol negotiation bytes
     * down the radio's raw TCP route into the PC HTTP parser. */
    (void)API(0x0803aa02u,two)(link,2u);
    return entry[16]==2u;
}
int rmlr_send(uint32_t link,uint32_t cb,const uint8_t *data,uint32_t size)
{
    uint8_t *entry=owned(link,cb);
    if(!entry || entry[16]!=2u || !data || !size || size>256u ||
       *(volatile uint32_t *)(const void *)(entry+12u)==UINT32_MAX)return -1;
    /* The ordinary SDK send waits forever on this shared encoder mutex.
     * Keep its same size/reserve/serialize sequence, but acquire with zero
     * wait. A busy native encoder is backpressure, never a reason to stall
     * the maintenance task. Lower driver timing needs separate qualification. */
    const uint32_t mutex=*(volatile uint32_t *)(uintptr_t)0x2002b190u;
    if(!mutex)return -1;
    if(!API(0x0803722eu,two)(mutex,0u))return 0;
    uint32_t encoded=0u;int result=0;
    header h={0xfdu,link,1u,{0u,0u,0u}};
    uint32_t okay=API(0x08046b10u,six)(h.type,link,1u,size,address(data),address(&encoded));
    if(okay!=1u || !encoded || encoded>1024u)result=-1;
    else {
        const uint32_t physical=*(volatile uint32_t *)(const void *)(entry+12u);
        uint32_t reserved=API(0x0804815eu,three)(physical,encoded,0x2002a990u);
        /* A zero reservation is ordinary backpressure. Any partial or
         * oversized reservation is uncertain: fail this stream rather than
         * resend a fragment into a potentially half-written frame. */
        if(reserved && reserved!=encoded)result=-1;
        if(reserved==encoded) {
            API(0x08058930u,void (*)(uint32_t,uint32_t,uint32_t,uint32_t))(
                physical,address(&h),address(data),size);
            result=(int)size;
        }
    }
    (void)API(0x080371f8u,one)(mutex);return result;
}
int rmlr_receive(uint32_t link,uint32_t cb,uint8_t *out,uint32_t capacity)
{
    uint8_t *entry=owned(link,cb);
    if(!entry || entry[16]!=2u || !out || !capacity || capacity>768u)return -2;
    uint32_t physical=0u,size=0u,pointer=0u;header h;
    if(!API(0x080477eeu,four)(address(&physical),address(&h),address(&size),address(&pointer)))return -2;
    if(h.type!=0xfdu || h.link!=link || h.linked!=1u ||
       physical!=*(volatile uint32_t *)(const void *)(entry+12u))return -2;
    if(!size || size>capacity || !pointer) {
        (void)API(0x08047878u,one)(0u);return -1;
    }
    /* Native Read copies the WHOLE frame and has no capacity argument. The
     * guarded peek above must happen before calling it, inside this callback. */
    uint32_t type=0u,copied=0u;
    uint32_t okay=API(0x0803a6b8u,four)(link,address(&type),address(&copied),address(out));
    return okay && copied==size?(int)copied:-1;
}
int rmlr_close(uint32_t link,uint32_t cb)
{
    if(!owned(link,cb))return 0;
    return API(0x0803a4f0u,one)(link)==1u;
}
