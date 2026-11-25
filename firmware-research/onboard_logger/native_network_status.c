/* Fixed read-only status for the owner's Main112.3 logging image.
 * No connect, disconnect, lease, timer, authentication, settings or TLS writes.
 * Other FileSystem.Read requests retain the installed handler unchanged.
 */
#include <stdint.h>

#define API(a,t) ((t)(uintptr_t)((a)|1u))
#define TOKEN UINT32_C(0x4c474e38)
#define OWNER UINT32_C(0x4c474338)
#define UNKNOWN UINT32_MAX

typedef uint32_t (*one)(uint32_t);
typedef struct { uint32_t link;uint16_t major,minor,reserved,length;const uint32_t *data; } request;
typedef void (*reply)(const request *,uint32_t,uint32_t,const void *);
typedef void (*original)(const request *,reply);

static const char host[]="192.168.50.10";

void rmn_status_get(const request *frame,reply answer)
{
    if(frame->length!=8u || !frame->data || frame->data[0]!=TOKEN) {
        API(0x081f15ecu,original)(frame,answer);return;
    }
    const volatile uint32_t *provision=(const volatile uint32_t *)(uintptr_t)0x081f0400u;
    if(frame->data[1]!=64u || provision[0]!=0x31444d52u || provision[1]!=1u || !provision[2]) {
        answer(frame,1u,0u,(const void *)0);return;
    }
    uint32_t output[17];
    for(volatile uint32_t *p=output;p<output+17u;++p)*p=0u;
    output[0]=64u;output[1]=0x314e4d52u;output[2]=1u;
    uint32_t *s=output+1u;
    s[2]=API(0x0806f266u,one)(1u);
    s[3]=API(0x0808738au,one)(1u);
    s[4]=API(0x0808738au,one)(4u);
    s[5]=API(0x0803eb66u,one)(0u);
    s[6]=API(0x080872fcu,one)(0u);
    s[7]=API(0x0810420au,one)(0u);
    const volatile uint32_t *backend=(const volatile uint32_t *)(uintptr_t)0xc0000190u;
    for(uint32_t i=6u;i<9u;++i) {
        uint32_t token=backend[i];
        if(token==OWNER)++s[10];
        else if(token)++s[11];
    }
    const volatile uint8_t *net=(const volatile uint8_t *)(uintptr_t)
        API(0x08087ea8u,one)(1u);
    s[9]=UNKNOWN;s[13]=3u;s[15]=UNKNOWN;
    if(net) {
        s[8]=net[4];s[9]=net[0xd9];s[15]=net[0xdb];
        uint32_t callback=*(const volatile uint32_t *)(const void *)(net+8u);
        s[13]=callback==0x080712e9u?0u:callback==0x081ea891u?1u:2u;
        s[12]=((uint32_t)net[0x34]|((uint32_t)net[0x35]<<8))==59747u;
        for(uint32_t i=0;i<sizeof(host);++i)
            if(net[0x36u+i]!=(uint8_t)host[i])s[12]=0u;
    }
    /* A snapshot of the installed tick's idle/open prerequisites. An owned
     * active connection intentionally blocks another open; this is not an
     * instruction to clear a lease or change any underlying setting. */
    s[14]=(s[11]?1u:0u)|(s[10]?2u:0u)|(s[2]!=1u?4u:0u)|
          (s[3]!=0u?8u:0u)|(s[4]!=0u?16u:0u)|(s[5]!=1u?32u:0u)|
          (!s[6]?64u:0u)|(s[7]?128u:0u)|(!s[8]?256u:0u)|(s[9]?512u:0u);
    answer(frame,0u,(uint32_t)sizeof(output),output);
}
