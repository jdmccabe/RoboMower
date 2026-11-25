/* No encryption, dynamic allocation, firmware write, settings or motion API.
 * Native gzip bytes remain unchanged. HMAC authenticates the saved bytes and
 * the PC's durable acknowledgement; it does not encrypt any mower memory. */
#include "native_delivery.h"
#include <string.h>

typedef struct {
    uint32_t phase,error,number,size,loaded,cursor,ack_valid;
    rmld_config config;
    rmld_source source;
    rmln_pending pending;
    uint8_t last_ack[RMLN_ACK_BYTES];
    uint8_t packet[RMLN_PACKET_LIMIT];
} delivery;

size_t rmld_context_bytes(void) { return sizeof(delivery); }

int rmld_init(void *context,const rmld_config *config,const rmld_source *source)
{
    if (!context || !config || !config->device || !config->key || !config->serial ||
        !source || !source->select || !source->read || !source->close) return 0;
    delivery *s=context;
    memset(s,0,sizeof(*s));s->config=*config;s->source=*source;
    s->phase=RMLD_SELECT;s->cursor=UINT32_MAX;return 1;
}

static void fail(delivery *s,uint32_t error)
{
    s->source.close(s->source.context);s->error=error;s->phase=RMLD_FAILED;
}

uint32_t rmld_poll(void *context)
{
    delivery *s=context;
    if(s->phase==RMLD_SELECT) {
        int result=s->source.select(s->source.context,s->cursor,&s->number,&s->size);
        if(result<0)return s->phase;
        if(!result){s->source.close(s->source.context);s->phase=RMLD_EMPTY;return s->phase;}
        if(!s->size || s->size>RMLN_FILE_LIMIT){fail(s,1u);return s->phase;}
        s->loaded=0;s->phase=RMLD_LOAD;
    } else if(s->phase==RMLD_LOAD) {
        uint32_t count=s->size-s->loaded,copied=0;
        if(count>512u)count=512u;
        int result=s->source.read(s->source.context,s->number,s->loaded,
                                s->packet+RMLN_HEADER_BYTES+s->loaded,count,&copied);
        if(result!=1 || !copied || copied>count){fail(s,2u);return s->phase;}
        s->loaded+=copied;
        if(s->loaded==s->size) {
            s->source.close(s->source.context);
            rmln_file file={s->config.device,s->config.key,s->packet+RMLN_HEADER_BYTES,
                            s->config.serial,s->size,s->number};
            memset(&s->pending,0,sizeof(s->pending));
            if(rmln_prepare(&s->pending,&file,s->packet,sizeof(s->packet))!=RMLU_OK)fail(s,3u);
            else s->phase=RMLD_READY;
        }
    }
    return s->phase;
}

size_t rmld_copy(const void *context,uint32_t offset,uint8_t *out,size_t capacity)
{
    const delivery *s=context;
    if(s->phase!=RMLD_READY || !out || offset>s->pending.packet_bytes)return 0;
    size_t size=s->pending.packet_bytes-offset;
    if(size>capacity)size=capacity;
    memcpy(out,s->packet+offset,size);return size;
}

int rmld_acknowledge(void *context,const uint8_t *ack,size_t size)
{
    delivery *s=context;
    if(!ack || size!=RMLN_ACK_BYTES)return 0;
    /* An ACK lost at the outer native RPC layer can be replayed safely. It
     * cannot advance the next pending file or change any original log. */
    uint8_t different=0;
    if(s->ack_valid) {
        for(size_t i=0;i<size;++i)different|=(uint8_t)(ack[i]^s->last_ack[i]);
        if(!different)return 1;
    }
    if(s->phase!=RMLD_READY || !rmln_acknowledged(&s->pending,ack,size))return 0;
    memcpy(s->last_ack,ack,size);s->ack_valid=1;s->cursor=s->number;
    memset(s->packet,0,sizeof(s->packet));memset(&s->pending,0,sizeof(s->pending));
    s->loaded=s->size=0;s->error=0;s->phase=RMLD_SELECT;return 1;
}

void rmld_retry(void *context)
{
    delivery *s=context;
    if(s->phase==RMLD_READY)return; /* Immutable pending bytes survive disconnect. */
    s->source.close(s->source.context);
    memset(s->packet,0,sizeof(s->packet));memset(&s->pending,0,sizeof(s->pending));
    s->loaded=s->size=0;s->error=0;s->phase=RMLD_SELECT;
}

void rmld_status(const void *context,uint32_t output[8])
{
    const delivery *s=context;
    output[0]=s->phase;output[1]=s->error;output[2]=s->number;output[3]=s->size;
    output[4]=s->loaded;output[5]=s->cursor;output[6]=s->pending.packet_bytes;output[7]=s->ack_valid;
}
