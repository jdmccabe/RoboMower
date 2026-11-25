/* Exact Main112.3 adapter. Uninstalled until its complete image/recovery pair
 * and data-only RPC pipeline are qualified. No encryption or motor API. */
#include "native_delivery.h"
#include <string.h>

#define API(a,t) ((t)(uintptr_t)((a)|1u))
#define U32(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define TOKEN 0x4c474338u
#define MAGIC 0x31444d52u
#define POOL 0x20022ab4u
#define COUNT 395u
#define EXT_LOW 0xc07b1000u
#define EXT_HIGH 0xc1000000u
#define CONFIG_ADDRESS 0x081f0400u
#define ORIGINAL_GET 0x0817268au
#define ORIGINAL_SET 0x08172718u
#define MATCH 0x081e9600u

typedef uint32_t (*one)(uint32_t);
typedef uint32_t (*two)(uint32_t,uint32_t);
typedef uint32_t (*three)(uint32_t,uint32_t,uint32_t);
typedef uint32_t (*four)(uint32_t,uint32_t,uint32_t,uint32_t);
typedef uint32_t (*six)(uint32_t,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t);
typedef struct { uint32_t event,argument,callback,timer,period;uint8_t category,used,starting,repeat,running,queued,pad[2]; } timer;
typedef struct { uint32_t magic,version,serial;uint8_t device[16],key[32];uint32_t crc; } provision;
typedef struct { uint32_t link;uint16_t major,minor,reserved,length;const uint32_t *data; } request;
typedef void (*reply)(const request *,uint32_t,uint32_t,const void *);
typedef void (*original)(const request *,reply);
typedef struct {
    uint32_t magic,bytes,descriptor,scan,lock;
    uint32_t file_open,file_handle,pad;
    uint8_t data[];
} context;

static const char base[]="GenericDataCollector/Channel8/Configs/RoboMowerTelemetry1_";
static const char extension[]=".cbor.gzip";
_Static_assert(sizeof(provision)==64u,"Private provision width");
_Static_assert(sizeof(timer)==28u,"Native timer descriptor width");
_Static_assert(offsetof(context,data)%8u==0u,"Owned state alignment");

static uint32_t address(const void *p) { return (uint32_t)(uintptr_t)p; }
static uint32_t valid(const provision *p)
{
    uint8_t device=0,key=0;
    for(uint32_t i=0;i<32u;++i){key|=p->key[i];if(i<16u)device|=p->device[i];}
    return p->magic==MAGIC && p->version==1u && p->serial && device && key && rml_crc32(p,60u)==p->crc;
}

/* This descriptor holds the single context until an ordinary application
 * restart. Its timer is deliberately never started: upload work is serviced
 * by the existing native RPC task, not an extra periodic task or interrupt. */
static void hold(uint32_t event,uint32_t argument) { (void)event;(void)argument; }

static uint32_t timer_heap_ready(void)
{
    const uint32_t control=0x20009698u,end=0x2001dea8u;
    if(U32(control+8u)!=end || U32(control+12u)<320u || U32(control+20u)!=0x80000000u)return 0;
    uint32_t block=U32(control);
    for(uint32_t i=0;i<128u;++i) {
        if(block<0x200096b0u || block>=end || (block&7u))return 0;
        uint32_t size=U32(block+4u),next=U32(block);
        if(size<16u || size>end-block || (size&7u) || next<block+size || next>end || (next&7u))return 0;
        if(size>=64u)return 1; /* Native xTimerCreate allocates44 plus heap header. */
        block=next;
    }
    return 0;
}

static uint32_t path(char output[100],uint32_t number)
{
    uint8_t digits[10];uint32_t count=0,offset=sizeof(base)-1u;
    if(!number)return 0;
    memcpy(output,base,offset);
    do{digits[count++]=(uint8_t)('0'+number%10u);number/=10u;}while(number);
    while(count)output[offset++]=(char)digits[--count];
    memcpy(output+offset,extension,sizeof(extension));return 1;
}

static uint32_t closed(context *c)
{
    if(!c->file_open)return 1;
    if(!API(0x08051c48u,one)(c->file_handle))return 0;
    c->file_open=0;return 1;
}

static uint32_t opened(context *c,uint32_t number,uint32_t *handle,uint32_t *size)
{
    char name[100];uint32_t info[54];
    if(!closed(c) || !path(name,number))return 0;
    /* Native FileSystem.Open(volume0,read+append-only-position flags9).
     * No write/create/truncate bit is set. Raw gzip is not transformed. */
    if(!API(0x08051c36u,six)(0u,address(handle),address(name),9u,address(base),0u))return 0;
    c->file_open=1;c->file_handle=*handle;
    uint32_t okay=API(0x08051e5cu,two)(*handle,address(info));
    if(okay)*size=info[0];
    if(!okay || !*size || *size>RMLN_FILE_LIMIT) {
        (void)closed(c);return 0;
    }
    return 1;
}

static int select_file(void *opaque,uint32_t after,uint32_t *number,uint32_t *size)
{
    context *c=opaque;uint32_t debug[24],minimum=0,maximum=0;
    if(!closed(c))return -1;
    if(!API(MATCH,one)(0u) || !API(0x080b67c0u,two)(8u,address(debug)))return -1;
    uint32_t handle=0;memcpy(&handle,(uint8_t *)debug+22u,4u);
    if(!API(0x080e49bau,three)(handle,address(&minimum),address(&maximum)))return -1;
    /* Hold the newest native number back by one rotation. This conservative
     * lag avoids pinning an immutable packet from a file still being closed.
     * Continuous recording makes it eligible when the next number appears. */
    if(maximum<=minimum || maximum==0u){c->scan=0;return 0;}
    --maximum;
    uint32_t next=after==UINT32_MAX || after<minimum?minimum:after+1u;
    if(!next)next=1u;
    if(c->scan>next)next=c->scan;
    if(next>maximum){c->scan=0;return 0;}
    uint32_t file=0;
    if(!opened(c,next,&file,size)){c->scan=next==UINT32_MAX?0:next+1u;return -1;}
    if(!closed(c))return -1;
    *number=next;c->scan=0;return 1;
}

static int read_file(void *opaque,uint32_t number,uint32_t offset,uint8_t *out,uint32_t capacity,uint32_t *copied)
{
    context *c=opaque;uint32_t file=0,size=0,position=0;*copied=0;
    if(!capacity || capacity>512u || !API(MATCH,one)(0u) || !opened(c,number,&file,&size))return 0;
    uint32_t okay=offset<=size && capacity<=size-offset;
    if(okay && offset)okay=API(0x08051dc4u,four)(file,offset,0u,address(&position)) && position==offset;
    if(okay)okay=API(0x08051c86u,four)(file,capacity,address(out),address(copied));
    uint32_t did_close=closed(c);
    return okay && did_close && *copied==capacity;
}

static void source_close(void *opaque) { (void)closed(opaque); }

static context *find_context(void)
{
    volatile timer *pool=(volatile timer *)(uintptr_t)POOL;
    for(uint32_t i=0;i<COUNT;++i) {
        if(pool[i].used && pool[i].callback==(address(hold)|1u)) {
            uint32_t pointer=pool[i].argument,size=(uint32_t)sizeof(context)+(uint32_t)rmld_context_bytes();
            if(pointer<EXT_LOW || pointer>EXT_HIGH-size || (pointer&7u))return NULL;
            context *c=(context *)(uintptr_t)pointer;
            return c->magic==MAGIC && c->bytes==size && c->descriptor==address((const void *)&pool[i])?c:NULL;
        }
    }
    return NULL;
}

static context *get_context(void)
{
    const provision *p=(const provision *)(uintptr_t)CONFIG_ADDRESS;
    if(!valid(p))return NULL;
    API(0x0804157au,void (*)(void))();
    context *c=find_context();
    if(c){(void)API(0x0804158au,one)(0u);return c;}
    volatile timer *pool=(volatile timer *)(uintptr_t)POOL;
    uint32_t available=0;
    for(uint32_t i=0;i<COUNT;++i) {
        if(pool[i].used && pool[i].callback==(address(hold)|1u))goto finish;
        if(!pool[i].used && !pool[i].queued)available=1;
    }
    if(!available || *(volatile uint8_t *)(uintptr_t)(POOL+COUNT*sizeof(timer)+4u)!=1u || !timer_heap_ready())goto finish;
    uint32_t size=(uint32_t)sizeof(context)+(uint32_t)rmld_context_bytes();
    /* Same allocator and scheduler lock as native malloc, with a handled NULL
     * result instead of the native malloc-failure hook's task-parking loop. */
    c=API(0x08044b12u,context *(*)(size_t))(size);
    if(!c)goto finish;
    if(address(c)<EXT_LOW || address(c)>EXT_HIGH-size || (address(c)&7u)){c=NULL;goto finish;}
    memset(c,0,size);c->bytes=size;
    rmld_config config={p->device,p->key,p->serial};
    rmld_source source={select_file,read_file,source_close,c};
    if(!rmld_init(c->data,&config,&source))goto free_context;
    c->descriptor=API(0x08036954u,three)(0u,address(c),address(hold)|1u);
    if(!c->descriptor)goto free_context;
    c->magic=MAGIC;goto finish;
free_context:
    API(0x08044dc8u,void (*)(void *))(c);c=NULL;
finish:
    (void)API(0x0804158au,one)(0u);return c;
}

void rmld_rpc_get(const request *frame,reply answer)
{
    if(frame->length!=8u || !frame->data || frame->data[0]!=TOKEN) {
        API(ORIGINAL_GET,original)(frame,answer);return;
    }
    /* Public FileSystem.Read, reserved virtual handle, fixed8-byte input. */
    uint32_t offset=frame->data[1]&0xffffu,limit=frame->data[1]>>16;
    if(!limit || limit>240u){answer(frame,1u,0u,NULL);return;}
    context *c=get_context();
    if(!c || __atomic_exchange_n(&c->lock,1u,__ATOMIC_ACQUIRE)){answer(frame,1u,0u,NULL);return;}
    union { uint32_t words[70];uint8_t bytes[280]; } output;
    uint32_t phase=rmld_poll(c->data);
    rmld_status(c->data,output.words+1u);memcpy(output.bytes+36u,&offset,4u);
    size_t count=rmld_copy(c->data,offset,output.bytes+40u,limit);
    output.words[0]=36u+(uint32_t)count;
    answer(frame,0u,(uint32_t)(40u+count),output.bytes);
    if(phase==RMLD_EMPTY || phase==RMLD_FAILED)rmld_retry(c->data);
    __atomic_store_n(&c->lock,0u,__ATOMIC_RELEASE);
}

void rmld_rpc_ack(const request *frame,reply answer)
{
    if(frame->length!=8u+RMLN_ACK_BYTES || !frame->data || frame->data[0]!=TOKEN || frame->data[1]!=RMLN_ACK_BYTES) {
        API(ORIGINAL_SET,original)(frame,answer);return;
    }
    context *c=get_context();
    if(!c || __atomic_exchange_n(&c->lock,1u,__ATOMIC_ACQUIRE)){answer(frame,1u,0u,NULL);return;}
    uint32_t okay=(uint32_t)rmld_acknowledge(c->data,(const uint8_t *)frame->data+8u,RMLN_ACK_BYTES);
    uint32_t written=RMLN_ACK_BYTES;
    answer(frame,okay?0u:1u,okay?4u:0u,okay?&written:NULL);
    __atomic_store_n(&c->lock,0u,__ATOMIC_RELEASE);
}
