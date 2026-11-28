/* Exact Main112.3 integration, UNINSTALLED until image/recovery qualification.
 * Data-only delivery over Internal Wi-Fi. No TLS/authentication/settings change,
 * new task, motion operation, cipher, firmware writer or vendor registration.
 * All native control work runs in the existing collector maintenance task.
 * Callbacks only publish transport state and copy bounded owned raw frames. */
#include "http_delivery.h"
#include "http_raw_sdk.h"
#include <string.h>
#define API(a,t) ((t)(uintptr_t)((a)|1u))
#define U32(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define POOL 0x20022ab4u
#define COUNT 395u
#define EXT_LOW 0xc07b1000u
#define EXT_HIGH 0xc1000000u
#define BACKEND 0xc000031cu
#define TOKEN 0x4c485432u
#define MAGIC 0x31544852u
#define DEFAULT_CALLBACK 0x080712e9u
#define CONNECT_TRAMPOLINE 0x081efd00u
#define DISPATCH_TRAMPOLINE 0x081efd20u
#define READ_TRAMPOLINE 0x081efd40u
#define PORT 59748u

typedef uint32_t (*one)(uint32_t);
typedef uint32_t (*two)(uint32_t,uint32_t);
typedef uint32_t (*three)(uint32_t,uint32_t,uint32_t);
typedef uint32_t (*four)(uint32_t,uint32_t,uint32_t,uint32_t);
typedef uint32_t (*five)(uint32_t,uint32_t,uint32_t,uint32_t,uint32_t);
typedef struct { uint32_t event,argument,callback,timer,period;uint8_t category,used,starting,repeat,running,queued,pad[2]; } timer;
typedef struct { uint32_t magic,bytes,descriptor,scan,lock,file_open,file_handle,pad;uint8_t data[]; } source_context;
typedef struct { uint32_t link;uint16_t major,minor,reserved,length;const uint32_t *data; } request;
typedef void (*reply)(const request *,uint32_t,uint32_t,const void *);
typedef void (*original_read)(const request *,reply);
enum { IDLE=0,CLAIM,TCP,ROOT,PORT_WAIT,READY,CLOSING };
enum { ROOT_NONE=0,ROOT_SENT,ROOT_ACK,ROOT_PORT_SENT,ROOT_READY };
typedef struct {
 volatile uint32_t magic,bytes,descriptor,source,lock,owned,phase,failed,yielded;
 volatile uint32_t net_sent,close_sent,close_ack,root_id,root_state,root_exists,attempts;
 volatile uint32_t net_events,net_connected,delay_from,delay_ms,error,timer_ptr;
 volatile uint32_t old_port,rx_count,rx_read,cycle,rx_busy,pad[2];
 uint8_t old_host[100],rx[768];
 uint8_t engine[];
} transport;
static const char host[100]="192.168.50.10";
static const char node[20]="WifiBle";
_Static_assert(sizeof(timer)==28u && offsetof(source_context,data)==32u,"Pinned native layout");
_Static_assert(offsetof(transport,engine)%8u==0u,"Owned context alignment");
void rmlt_net_event(uint32_t,uint32_t);
void rmlt_link_event(uint32_t,uint32_t);
uint32_t rmlt_backend_connect(uint32_t,uint32_t);
uint32_t rmlt_backend_dispatch(uint32_t,uint32_t,uint32_t);
void rmlt_status_get(const request *,reply);
void rmlt_tick(uint32_t);
int rmlt_io_open(void *);
int rmlt_io_connected(void *);
int rmlt_io_write(void *,const uint8_t *,uint32_t);
int rmlt_io_read(void *,uint8_t *,uint32_t);
void rmlt_io_close(void *);
static uint32_t address(const void *p){return (uint32_t)(uintptr_t)p;}
static void hold(uint32_t event,uint32_t arg){(void)event;(void)arg;}
size_t rmlt_context_bytes(void){return sizeof(transport)+rmlh_context_bytes();}
static uint8_t *network(void){return API(0x08087ea8u,uint8_t *(*)(uint32_t))(2u);}
static uint32_t net_state(void){uint8_t *n=network();return n?U32(address(n)+0xb8u):UINT32_MAX;}
static uint32_t owns(const transport *c){return __atomic_load_n(&c->owned,__ATOMIC_ACQUIRE)==1u;}
static uint32_t callback(void){uint8_t *n=network();return n?U32(address(n)+8u):0u;}
static uint32_t target(void)
{
 uint8_t *n=network();
 return n && *(volatile uint16_t *)(void *)(n+0x34u)==PORT && !memcmp(n+0x36u,host,sizeof(host));
}
static uint32_t pointer_timer(uint32_t p)
{return p>=POOL && p<POOL+COUNT*sizeof(timer) && (p-POOL)%sizeof(timer)==0u;}
static transport *find_context(void)
{
 volatile timer *pool=(volatile timer *)(uintptr_t)POOL;
 for(uint32_t i=0;i<COUNT;++i)if(pool[i].used && pool[i].callback==(address(hold)|1u)) {
  uint32_t p=pool[i].argument,size=(uint32_t)rmlt_context_bytes();
  if(p<EXT_LOW || p>EXT_HIGH-size || (p&7u))return NULL;
  transport *c=(transport *)(uintptr_t)p;
  return c->magic==MAGIC && c->bytes==size && c->descriptor==address((const void *)&pool[i])?c:NULL;
 }
 return NULL;
}
static uint32_t heap_ready(void)
{
 const uint32_t control=0x20009698u,end=0x2001dea8u;
 if(U32(control+8u)!=end || U32(control+12u)<320u || U32(control+20u)!=0x80000000u)return 0;
 uint32_t p=U32(control);
 for(uint32_t i=0;i<128u;++i) {
  if(p<0x200096b0u || p>=end || (p&7u))return 0;
  uint32_t size=U32(p+4u),next=U32(p);
  if(size<16u || size>end-p || (size&7u) || next<p+size || next>end || (next&7u))return 0;
  if(size>=64u)return 1;
  p=next;
 }
 return 0;
}
transport *rmlt_context(void)
{
 transport *c=find_context();if(c)return c;
 source_context *s=API(0x081f13d4u,source_context *(*)(void))();
 if(!s || address(s)<EXT_LOW || address(s)>EXT_HIGH-32u-(uint32_t)rmld_context_bytes() ||
    s->magic!=0x31444d52u || s->bytes!=32u+(uint32_t)rmld_context_bytes())return NULL;
 API(0x0804157au,void (*)(void))();c=find_context();if(c)goto finish;
 volatile timer *pool=(volatile timer *)(uintptr_t)POOL;uint32_t available=0;
 for(uint32_t i=0;i<COUNT;++i) {
  if(pool[i].used && pool[i].callback==(address(hold)|1u))goto finish;
  if(!pool[i].used && !pool[i].queued)available=1u;
 }
 if(!available || *(volatile uint8_t *)(uintptr_t)(POOL+COUNT*sizeof(timer)+4u)!=1u || !heap_ready())goto finish;
 uint32_t size=(uint32_t)rmlt_context_bytes();
 c=API(0x08044b12u,transport *(*)(size_t))(size);
 if(!c)goto finish;
 if(address(c)<EXT_LOW || address(c)>EXT_HIGH-size || (address(c)&7u)){c=NULL;goto finish;}
 memset(c,0,size);c->bytes=size;c->source=address(s);
 rmlh_io io={c,rmlt_io_open,rmlt_io_connected,rmlt_io_write,rmlt_io_read,rmlt_io_close};
 if(!rmlh_init(c->engine,s->data,&io))goto free_context;
 c->descriptor=API(0x08036954u,three)(0u,address(c),address(hold)|1u);
 if(!c->descriptor)goto free_context;
 c->magic=MAGIC;goto finish;
free_context:
 API(0x08044dc8u,void (*)(void *))(c);c=NULL;
finish:
 (void)API(0x0804158au,one)(0u);return c;
}
/* Verify the actual installed jump sites, not an opt-in variable. A component
 * blob alone can never reserve the role without both admission/event hooks. */
static uint32_t branch_target(uint32_t at)
{
 uint16_t a=*(volatile uint16_t *)(uintptr_t)at,b=*(volatile uint16_t *)(uintptr_t)(at+2u);
 if((a&0xf800u)!=0xf000u || (b&0xd000u)!=0x9000u)return 0;
 uint32_t sign=(a>>10)&1u,j1=(b>>13)&1u,j2=(b>>11)&1u;
 uint32_t delta=(sign<<24)|((1u^(j1^sign))<<23)|((1u^(j2^sign))<<22)|((uint32_t)(a&1023u)<<12)|((uint32_t)(b&2047u)<<1);
 if(sign)delta|=0xfe000000u;
 return at+4u+delta;
}
static uint32_t hooks_ready(void)
{
 return branch_target(0x0806f044u)==(address(rmlt_backend_connect)&~1u) &&
  branch_target(0x08070718u)==(address(rmlt_backend_dispatch)&~1u) &&
  branch_target(0x081ea800u)==(address(rmlt_tick)&~1u) &&
  branch_target(0x081f15ecu)==(address(rmlt_status_get)&~1u);
}
uint32_t rmlt_backend_connect(uint32_t backend,uint32_t client)
{
 transport *c=find_context();
 if(backend==2u && c && owns(c)) {__atomic_store_n(&c->yielded,1u,__ATOMIC_RELEASE);return 0;}
 return API(CONNECT_TRAMPOLINE,two)(backend,client);
}
uint32_t rmlt_backend_dispatch(uint32_t backend,uint32_t event,uint32_t arg)
{
 transport *c=find_context();
 if(backend==BACKEND && c && owns(c)) {
  /* The original event's argument may be an ephemeral pointer. Never save or
   * replay it. Yield the resource instead; normal clients retain native retry. */
  __atomic_store_n(&c->yielded,1u,__ATOMIC_RELEASE);return 0;
 }
 return API(DISPATCH_TRAMPOLINE,three)(backend,event,arg);
}
static uint32_t other_clients(void)
{
 uint32_t result=0;
 for(uint32_t i=0;i<3u;++i){uint32_t v=U32(BACKEND+24u+i*4u);if(v && v!=TOKEN)++result;}
 return result;
}
static uint32_t own_slots(void)
{
 uint32_t count=0;
 for(uint32_t i=0;i<3u;++i)if(U32(BACKEND+24u+i*4u)==TOKEN)++count;
 return count;
}
static uint32_t auto_disabled(void)
{
 uint32_t descriptor=U32(BACKEND);if(!descriptor)return 0;
 if(!*(volatile uint8_t *)(uintptr_t)(descriptor+19u))return 1;
 uint8_t value=255u;uint32_t section=API(0x08071ba6u,one)(2u);
 uint32_t key=API(0x08071ad0u,two)(0x1c0u,2u);
 return API(0x080380a4u,five)(0x1f1u,key,section,1u,address(&value))==1u && value==0u;
}
/* Same native timer bookkeeping and FreeRTOS commands, but zero queue wait.
 * Stopping a timer does not cancel queued callbacks: the event hook is required. */
static uint32_t pause_timer(timer *t)
{
 uint8_t starting=t->starting,repeat=t->repeat;t->starting=0;t->repeat=0;
 if(!t->running)return 1;
 if(API(0x08041f3au,five)(t->timer,3u,0u,0u,0u)==1u){t->running=0;return 1;}
 t->starting=starting;t->repeat=repeat;return 0;
}
static uint32_t resume_timer(timer *t)
{
 if(API(0x08041f3au,five)(t->timer,4u,5000u,0u,0u)!=1u)return 0;
 t->period=5000u;t->repeat=1;t->starting=0;t->running=1;return 1;
}
int rmlt_io_open(void *opaque)
{
 transport *c=opaque;
 if(c->phase!=IDLE || owns(c) || __atomic_load_n(&c->rx_busy,__ATOMIC_ACQUIRE))return -1;
 uint32_t now=API(0x0803e9b0u,one)(0u);
 if(c->delay_ms && (uint32_t)(now-c->delay_from)<c->delay_ms)return -1;
 c->failed=c->yielded=c->net_sent=c->close_sent=c->close_ack=0;
 c->net_connected=c->root_exists=c->root_state=c->rx_count=c->rx_read=0;
 c->error=0;c->phase=CLAIM;++c->attempts;return 1;
}
static uint32_t healthy(transport *c)
{
 return owns(c) && !c->failed && !__atomic_load_n(&c->yielded,__ATOMIC_ACQUIRE) &&
  network() && network()[4] && !network()[0xd9] && !network()[0x9e] &&
  callback()==(address(rmlt_net_event)|1u) && target() && own_slots()==1u && !other_clients();
}
int rmlt_io_connected(void *opaque)
{
 transport *c=opaque;
 if(c->failed || c->yielded || c->phase==CLOSING || c->phase==IDLE)return -1;
 return c->phase==READY && healthy(c)?1:0;
}
int rmlt_io_write(void *opaque,const uint8_t *data,uint32_t size)
{
 transport *c=opaque;
 if(c->phase!=READY || !healthy(c) || net_state()!=2u)return -1;
 return rmlr_send(c->root_id,address(rmlt_link_event)|1u,data,size);
}
int rmlt_io_read(void *opaque,uint8_t *out,uint32_t capacity)
{
 transport *c=opaque;
 if(c->phase!=READY || !healthy(c))return -1;
 uint32_t count=__atomic_load_n(&c->rx_count,__ATOMIC_ACQUIRE);
 if(c->rx_read>count || count>sizeof(c->rx))return -1;
 count-=c->rx_read;if(count>capacity)count=capacity;
 memcpy(out,c->rx+c->rx_read,count);c->rx_read+=count;return (int)count;
}
void rmlt_io_close(void *opaque){transport *c=opaque;c->phase=CLOSING;}
void rmlt_net_event(uint32_t event,uint32_t socket)
{
 transport *c=find_context();
 if(socket!=2u || !c || !owns(c)) {
  API(DEFAULT_CALLBACK,void (*)(uint32_t,uint32_t))(event,socket);return;
 }
 ++c->net_events;
 if(event==0x01f20002u)c->net_connected=1u;
 if(event==0x01f20003u || event==0x01f20005u){c->failed=1u;c->error=20u;}
 if(event==0x01f20004u) {
  if(c->phase==CLOSING && c->close_sent)c->close_ack=1u;
  else {c->failed=1u;c->error=24u;}
 }
}
void rmlt_link_event(uint32_t event,uint32_t link)
{
 transport *c=find_context();if(!c || !owns(c) || link!=c->root_id)return;
 if(event==0x00cb0000u) {
  if(__atomic_exchange_n(&c->rx_busy,1u,__ATOMIC_ACQUIRE)){c->failed=1u;c->error=23u;return;}
  uint32_t count=__atomic_load_n(&c->rx_count,__ATOMIC_RELAXED);
  /* Native RAW callbacks are serialized by the receive dispatcher. There are
   * no control sends, file reads or hashes here, so it cannot reenter itself. */
  int copied;
  if(count<sizeof(c->rx))copied=rmlr_receive(link,address(rmlt_link_event)|1u,c->rx+count,(uint32_t)sizeof(c->rx)-count);
  else {
   uint8_t discard; /* Still consume/reject this owned frame when full. */
   (void)rmlr_receive(link,address(rmlt_link_event)|1u,&discard,1u);copied=-1;
  }
  if(copied>0)__atomic_store_n(&c->rx_count,count+(uint32_t)copied,__ATOMIC_RELEASE);
  else {c->failed=1u;c->error=21u;}
  __atomic_store_n(&c->rx_busy,0u,__ATOMIC_RELEASE);
 } else if(event==0x00cb0005u && c->root_state==ROOT_SENT)c->root_state=ROOT_ACK;
 else if(event==0x00cb000du && c->root_state==ROOT_PORT_SENT)c->root_state=ROOT_READY;
 else if(event==0x00cb0006u || event==0x00cb0011u){c->failed=1u;c->error=22u;}
}
static void refuse(transport *c,uint32_t error){c->error=error;c->failed=1u;}
static void claim(transport *c)
{
 if(!hooks_ready()){refuse(c,1u);return;}
 if(API(0x0803eb66u,one)(0u)!=1u || !API(0x080872fcu,one)(0u) || API(0x0810420au,one)(0u) || !auto_disabled()) {refuse(c,2u);return;}
 if(!rmlr_register(address(rmlt_link_event)|1u)){refuse(c,3u);return;}
 uint8_t *n=network(),*cell=API(0x08087ea8u,uint8_t *(*)(uint32_t))(5u);
 uint32_t tp=U32(BACKEND+20u);
 if(!n || !cell || !pointer_timer(tp)){refuse(c,4u);return;}
 timer *t=(timer *)(uintptr_t)tp;
 if(!t->used || t->period!=5000u || !t->repeat){refuse(c,5u);return;}
 API(0x0804157au,void (*)(void))();
 uint32_t okay=n[4]==1u && !n[0xd9] && !n[0x9e] && U32(address(n)+0xb8u)==0u &&
  U32(address(n)+8u)==DEFAULT_CALLBACK && (!cell[4] || U32(address(cell)+0xb8u)==0u) &&
  *(volatile uint8_t *)(uintptr_t)(BACKEND+12u)==1u && !other_clients() && !own_slots() &&
  U32(address(n)+0xbcu)==51u && !memcmp(n+0xc0u,node,8u) && U32(address(n)+0xd4u)==5u;
 if(okay) {
  __atomic_store_n(&c->owned,1u,__ATOMIC_RELEASE);
  if(API(0x080718e0u,two)(BACKEND,TOKEN)!=1u){__atomic_store_n(&c->owned,0u,__ATOMIC_RELEASE);okay=0;}
  else {memcpy(c->old_host,n+0x36u,100u);c->old_port=*(uint16_t *)(void *)(n+0x34u);c->timer_ptr=tp;}
 }
 (void)API(0x0804158au,one)(0u);
 if(!okay){refuse(c,6u);return;}
 if(!pause_timer(t)){refuse(c,7u);c->phase=CLOSING;return;}
 (void)API(0x0808734au,two)(2u,address(rmlt_net_event)|1u);
 c->phase=TCP;
 if(API(0x0808730cu,three)(2u,address(host),PORT)==1u)c->net_sent=1u;
 else {refuse(c,8u);c->phase=CLOSING;}
}
static uint32_t retire(transport *c,uint32_t restore_target,uint32_t now)
{
 timer *t=(timer *)(uintptr_t)c->timer_ptr;
 /* Keep ownership until the original idle timer can be restored. A full
  * native timer command queue is known refusal and is retried next tick. */
 if(pointer_timer(c->timer_ptr) && t->used && U32(BACKEND+20u)==c->timer_ptr &&
    *(volatile uint8_t *)(uintptr_t)(BACKEND+12u)==1u && !other_clients() && !resume_timer(t))return 0;
 API(0x0804157au,void (*)(void))();uint8_t *n=network();
 if(n && U32(address(n)+8u)==(address(rmlt_net_event)|1u)) {
  if(restore_target && target()){memcpy(n+0x36u,c->old_host,100u);*(uint16_t *)(void *)(n+0x34u)=(uint16_t)c->old_port;}
  (void)API(0x0808734au,two)(2u,DEFAULT_CALLBACK);
 }
 /* Remove only our own lease after close completion. Calling the ordinary
  * last-client detach would enqueue another disconnect after ownership ends. */
 for(uint32_t i=0;i<3u;++i)if(U32(BACKEND+24u+i*4u)==TOKEN)U32(BACKEND+24u+i*4u)=0u;
 __atomic_store_n(&c->owned,0u,__ATOMIC_RELEASE);
 (void)API(0x0804158au,one)(0u);
 c->phase=IDLE;c->delay_from=now;c->delay_ms=c->yielded?30000u:1000u;return 1;
}
void rmlt_control_step(transport *c,uint32_t now)
{
 if(c->phase==CLAIM){if(c->failed)c->phase=CLOSING;else claim(c);return;}
 if(!owns(c)){if(c->phase==CLOSING)c->phase=IDLE;return;}
 if(c->phase!=CLOSING && (!healthy(c) || API(0x0803eb66u,one)(0u)!=1u || !API(0x080872fcu,one)(0u)))c->phase=CLOSING;
 if(c->phase==CLOSING) {
  if(__atomic_load_n(&c->rx_busy,__ATOMIC_ACQUIRE))return;
  if(c->root_exists){(void)rmlr_close(c->root_id,address(rmlt_link_event)|1u);c->root_exists=0;}
  uint8_t *n=network();
  if(!n || !target() || callback()!=(address(rmlt_net_event)|1u) || other_clients()) {
   /* An unexpected foreign change is never disconnected or overwritten. */
   (void)retire(c,0u,now);return;
  }
  if((!c->net_sent || c->close_ack) && net_state()==0u){(void)retire(c,1u,now);return;}
  if(!c->close_sent && n[4]) {
   c->close_sent=1u; /* Publish before a fast native completion callback. */
   if(API(0x08087368u,one)(2u)!=1u)c->close_sent=0u;
  }
  return;
 }
 if(c->phase==TCP && net_state()==2u) {
  uint32_t prefix=API(0x0806f026u,one)(2u);
  if((prefix&0xffff0000u)!=0x80280000u || !(prefix&0xff00u)){refuse(c,9u);return;}
  c->root_id=(prefix&0xffffff00u)|0x80u|(c->attempts&0x7fu);
  if(API(0x08035fdcu,two)(0x200383b8u,c->root_id) || API(0x080473c8u,one)(c->root_id)!=UINT32_MAX) {refuse(c,10u);return;}
  c->root_state=ROOT_SENT;c->phase=ROOT;
  if(API(0x0803a3e8u,four)(51u,address(node),address(rmlt_link_event)|1u,c->root_id)!=1u){refuse(c,11u);return;}
  c->root_exists=1u;
 }
 if(c->phase==ROOT && c->root_state==ROOT_ACK) {
  if(!rmlr_select(c->root_id,address(rmlt_link_event)|1u)){refuse(c,12u);return;}
  c->root_state=ROOT_PORT_SENT;c->phase=PORT_WAIT;
  if(API(0x0803a4aeu,two)(c->root_id,5u)!=1u)refuse(c,13u);
 }
 if(c->phase==PORT_WAIT && c->root_state==ROOT_READY)c->phase=READY;
 if(c->phase==READY && net_state()!=2u){refuse(c,14u);c->phase=CLOSING;}
}
void rmlt_tick(uint32_t cycle)
{
 if(!cycle)return;
 transport *c=rmlt_context();
 if(!c || __atomic_exchange_n(&c->lock,1u,__ATOMIC_ACQUIRE))return;
 c->cycle=cycle;uint32_t now=API(0x0803e9b0u,one)(0u);
 rmlt_control_step(c,now);
 source_context *s=(source_context *)(uintptr_t)c->source;
 if(!__atomic_exchange_n(&s->lock,1u,__ATOMIC_ACQUIRE)) {
  /* Bounded burst at the existing ~5s maintenance cadence. File/hash work
   * stays in this task; no native control lifecycle call occurs in the loop. */
  for(uint32_t i=0;i<16u;++i)(void)rmlh_step(c->engine,now);
  __atomic_store_n(&s->lock,0u,__ATOMIC_RELEASE);
 }
 rmlt_control_step(c,now);__atomic_store_n(&c->lock,0u,__ATOMIC_RELEASE);
}
void rmlt_status_get(const request *frame,reply answer)
{
 if(frame->length!=8u || !frame->data || frame->data[0]!=TOKEN || frame->data[1]!=64u) {
  API(READ_TRAMPOLINE,original_read)(frame,answer);return;
 }
 uint32_t out[17]={64u,MAGIC,1u};transport *c=find_context();
 if(c) {
  uint32_t h[6];rmlh_status(c->engine,h);
  out[3]=c->phase;out[4]=owns(c);out[5]=c->error;out[6]=c->root_id;out[7]=c->root_state;
  out[8]=net_state();out[9]=__atomic_load_n(&c->rx_count,__ATOMIC_ACQUIRE);out[10]=c->attempts;
  out[11]=h[1];out[12]=h[2];out[13]=c->close_ack;out[14]=c->yielded;
  out[15]=*(volatile uint8_t *)(uintptr_t)(BACKEND+12u);out[16]=c->cycle;
 }
 answer(frame,0u,sizeof(out),out);
}
