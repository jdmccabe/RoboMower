/* Diagnostic only: observe existing retries through the native debug logger.
 * No new RPC, writable static storage, connection, settings or security change.
 * The original retry helper still runs once between the two snapshots.
 */
#include "native_network_status.c"

typedef void (*debug_log)(uint32_t,const char *,uint32_t,const char *,...);

static void trace_reply(const request *frame,uint32_t result,uint32_t length,const void *data)
{
    if(result || length!=68u || !data) return;
    const uint32_t *s=(const uint32_t *)data+1u;
    if(s[0]!=0x314e4d52u || s[1]!=1u) return;
    uint32_t states=(s[2]&255u)|((s[3]&255u)<<8)|((s[4]&255u)<<16)|((s[5]&255u)<<24);
    uint32_t flags=(s[6]&255u)|((s[7]&255u)<<8)|((s[8]&255u)<<16)|((s[9]&255u)<<24);
    uint32_t leases=(s[10]&255u)|((s[11]&255u)<<8)|((s[12]&255u)<<16)|((s[13]&255u)<<24);
    API(0x0803fa7cu,debug_log)(0u,"RoboMowerNet.c",1u,"^%u^%u^%u^%u^%u^%u^%u",
        frame->link,(uint32_t)frame->reserved,states,flags,leases,s[14],s[15]);
}

void rmn_retry_trace(uint32_t cycle,uint32_t phase)
{
    if(!cycle || cycle%12u || phase>1u) return;
    const uint32_t args[2]={TOKEN,64u};
    const request frame={cycle,4826u,4u,(uint16_t)phase,8u,args};
    rmn_status_get(&frame,trace_reply);
}
