/* Read-only owner diagnostic. No new RPC, task, mutable static state,
 * authentication, setting, network control, allocation or motion operation.
 * The caller still runs the unchanged existing retry between phases.
 */
#include <stdint.h>
#define API(a,t) ((t)(uintptr_t)((a)|1u))
#define OWNER UINT32_C(0x4c474338)
typedef uint32_t (*one)(uint32_t);
typedef void (*debug_log)(uint32_t,const char *,uint32_t,const char *,...);
static const uint8_t backend_for_socket[8]={0u,1u,2u,0u,1u,2u,3u,3u};
static const char pc[]="192.168.50.10";

void rmn_retry_trace(uint32_t cycle,uint32_t phase)
{
    if(!cycle || phase>1u || !(cycle==12u || cycle==24u || cycle==60u || cycle%120u==0u)) return;
    uint32_t power=API(0x0803eb66u,one)(0u)&255u;
    uint32_t ready=API(0x080872fcu,one)(0u)&255u;
    for(uint32_t socket=0u;socket<8u;++socket) {
        const volatile uint8_t *net=(const volatile uint8_t *)(uintptr_t)API(0x08087ea8u,one)(socket);
        if(!net) continue;
        uint32_t backend_id=backend_for_socket[socket];
        const volatile uint32_t *backend=(const volatile uint32_t *)(uintptr_t)
            (0xc0000004u+backend_id*0x18cu);
        uint32_t own=0u,foreign=0u;
        for(uint32_t i=6u;i<9u;++i) {
            if(backend[i]==OWNER)++own;
            else if(backend[i])++foreign;
        }
        uint32_t states=(API(0x0808738au,one)(socket)&255u)|((uint32_t)net[4]<<8)|
            ((uint32_t)net[0xd9]<<16)|((uint32_t)net[0xda]<<24);
        uint32_t flags=(API(0x0806f266u,one)(backend_id)&255u)|(power<<8)|(ready<<16)|
            ((uint32_t)net[0xdb]<<24);
        uint32_t callback=*(const volatile uint32_t *)(const void *)(net+8u);
        uint32_t kind=callback==0u?0u:callback==0x080712e9u?1u:callback==0x081ea891u?2u:3u;
        uint32_t port=(uint32_t)net[0x34]|((uint32_t)net[0x35]<<8);
        uint32_t target=port==59747u;
        for(uint32_t i=0u;i<sizeof(pc);++i) if(net[0x36u+i]!=(uint8_t)pc[i])target=0u;
        uint32_t owners=own|(foreign<<8)|(kind<<16)|(target<<24);
        uint32_t port_id=(uint32_t)net[6]|((uint32_t)net[7]<<8)|((uint32_t)net[0x9e]<<16);
        uint32_t stored_state=*(const volatile uint32_t *)(const void *)(net+0xb8u);
        /* D9 is reported TLS; 9E is the requested TLS byte at the pinned
         * native setter. Neither byte is changed here. */
        API(0x0803fa7cu,debug_log)(0u,"RoboMowerSlots.c",1u,"^%u^%u^%u^%u^%u^%u^%u",
            cycle,socket|(phase<<8),states,flags,owners,port_id,stored_state);
    }
}
