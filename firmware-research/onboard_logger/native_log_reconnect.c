/* Main112.3 native framed saved-log client. Uninstalled until qualification.
 * Uses the existing native TCP endpoint and fixed public saved-file adapter.
 * No HTTP/raw-root handshake, protocol registration, extra task, cipher,
 * authentication, settings, firmware writer, or motion operation.
 * Native callbacks publish only numeric state; source work stays on maintenance.
 */
#include "native_delivery.h"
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
enum { OP_NONE=0,OP_OPEN,OP_CLOSE };
#define SESSION_MS 135000u /*15s connect + existing120s PC session.*/
typedef struct {
 volatile uint32_t magic,bytes,descriptor,source,lock,owned,phase,failed,yielded;
 volatile uint32_t net_sent,close_sent,close_ack,attempts,net_events,connected;
 volatile uint32_t delay_from,delay_ms,error,timer_ptr,old_port,cycle;
 volatile uint32_t pending,terminal,last_event,started,source_phase,cursor,source_error,failures,attempt_cursor;
 uint8_t old_host[100];
} transport;
static const char host[100]="192.168.50.10";
static const char node[20]="WifiBle";
_Static_assert(sizeof(timer)==28u && offsetof(source_context,data)==32u,"Pinned native layout");
void rmlt_net_event(uint32_t,uint32_t);
uint32_t rmlt_backend_connect(uint32_t,uint32_t);
uint32_t rmlt_backend_dispatch(uint32_t,uint32_t,uint32_t);
void rmlt_status_get(const request *,reply);
void rmlt_tick(uint32_t);
int rmlt_io_open(void *);
void rmlt_io_close(void *);
static uint32_t address(const void *p){return (uint32_t)(uintptr_t)p;}
static void hold(uint32_t event,uint32_t arg){(void)event;(void)arg;}
size_t rmlt_context_bytes(void){return sizeof(transport);}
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
  branch_target(0x081ea948u)==(address(rmlt_tick)&~1u) &&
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
 if(c->phase!=IDLE || owns(c))return -1;
 uint32_t now=API(0x0803e9b0u,one)(0u);
 if(c->delay_ms && (uint32_t)(now-c->delay_from)<c->delay_ms)return -1;
 c->failed=c->yielded=c->net_sent=c->close_sent=c->close_ack=0u;
 c->connected=c->terminal=c->last_event=c->pending=0u;
 source_context *s=(source_context *)(uintptr_t)c->source;uint32_t state[8];
 rmld_status(s->data,state);c->attempt_cursor=state[5];
 c->started=now;c->error=0u;c->phase=CLAIM;++c->attempts;return 1;
}
static uint32_t healthy(const transport *c)
{
 uint8_t *n=network();
 return owns(c) && !c->failed && !__atomic_load_n(&c->yielded,__ATOMIC_ACQUIRE) &&
  n && n[4] && !n[0xd9] && !n[0x9e] &&
  callback()==(address(rmlt_net_event)|1u) && target() && own_slots()==1u && !other_clients();
}
void rmlt_io_close(void *opaque){transport *c=opaque;c->phase=CLOSING;}
void rmlt_net_event(uint32_t event,uint32_t socket)
{
 transport *c=find_context();
 /* A queued callback from an ended attempt must never be forwarded into a
  * later native client's callback. This function is installed only on socket2. */
 if(socket!=2u || !c || !owns(c))return;
 ++c->net_events;c->last_event=event;
 if(event==0x01f20002u && c->pending==OP_OPEN) {
  c->pending=OP_NONE;c->terminal=0u;c->connected=1u;
  if(c->phase!=CLOSING)c->phase=READY;
 } else if(event==0x01f20003u && c->pending==OP_OPEN) {
  /* The exact native failed-open handler posts3 and leaves the socket idle.
   * It is already terminal; issuing an idle disconnect adds a new unresolved
   * operation. Do not confuse a bare idle observation with this receipt. */
  c->pending=OP_NONE;c->terminal=event;c->failed=1u;c->error=20u;c->phase=CLOSING;
 } else if(event==0x01f20004u && c->pending==OP_CLOSE) {
  c->pending=OP_NONE;c->terminal=event;c->close_ack=1u;c->connected=0u;c->phase=CLOSING;
 } else if(event==0x01f20005u) {
  /* Native peer-close posts5 then moves to idle. A separate outstanding
   * command still needs its own reply;5 cannot acknowledge a queued close. */
  c->terminal=event;c->connected=0u;c->phase=CLOSING;
 }
}
static void refuse(transport *c,uint32_t error){c->error=error;c->failed=1u;}
static void claim(transport *c)
{
 if(!hooks_ready()){refuse(c,1u);return;}
 if(API(0x0803eb66u,one)(0u)!=1u || !API(0x080872fcu,one)(0u) || API(0x0810420au,one)(0u) || !auto_disabled()) {refuse(c,2u);return;}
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
 c->phase=TCP;c->pending=OP_OPEN;c->net_sent=1u;
 if(API(0x0808730cu,three)(2u,address(host),PORT)!=1u) {
  c->pending=OP_NONE;c->net_sent=0u;refuse(c,8u);c->phase=CLOSING;
 }
}
static uint32_t retire(transport *c,uint32_t restore_target,uint32_t now)
{
 source_context *s=(source_context *)(uintptr_t)c->source;uint32_t state[8];
 rmld_status(s->data,state);
 uint32_t progressed=state[7] && state[5]!=c->attempt_cursor;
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
 if(progressed)c->failures=0u;else if(c->failures<5u)++c->failures;
 uint32_t delay=c->failures?5000u<<(c->failures-1u):5000u;
 if(delay>60000u)delay=60000u;
 if(c->yielded && delay<30000u)delay=30000u;
 c->phase=IDLE;c->delay_from=now;c->delay_ms=delay;return 1;
}
void rmlt_control_step(transport *c,uint32_t now)
{
 if(c->phase==CLAIM){if(c->failed)c->phase=CLOSING;else claim(c);return;}
 if(!owns(c)){if(c->phase==CLOSING)c->phase=IDLE;return;}
 if(c->phase!=CLOSING && (!healthy(c) || API(0x0803eb66u,one)(0u)!=1u ||
    !API(0x080872fcu,one)(0u) || (uint32_t)(now-c->started)>=SESSION_MS))c->phase=CLOSING;
 if(c->phase!=CLOSING)return;
 uint8_t *n=network();
 if(!n || !target() || callback()!=(address(rmlt_net_event)|1u) || other_clients()) {
  (void)retire(c,0u,now);return; /* Never alter a foreign target/callback/client. */
 }
 if(c->pending!=OP_NONE)return; /* Never overlap OPEN and CLOSE commands. */
 if((!c->net_sent || c->terminal) && net_state()==0u) {
  (void)retire(c,1u,now);return;
 }
 /* A native terminal handler posts3/4/5 before storing idle. Never enqueue
  * another disconnect during that transition,even if callback delivery
  * preempts the native state store. Bare idle is not a completion receipt.
  * A truly unanswered accepted OPEN/CLOSE retains ownership above. */
 if(c->terminal || net_state()!=2u)return;
 if(!c->close_sent && n[4]) {
  c->pending=OP_CLOSE;c->close_sent=1u;
  if(API(0x08087368u,one)(2u)!=1u){c->pending=OP_NONE;c->close_sent=0u;}
 }
}
void rmlt_tick(uint32_t cycle)
{
 if(!cycle)return;
 transport *c=rmlt_context();
 if(!c || __atomic_exchange_n(&c->lock,1u,__ATOMIC_ACQUIRE))return;
 c->cycle=cycle;uint32_t now=API(0x0803e9b0u,one)(0u);
 rmlt_control_step(c,now);
 source_context *s=(source_context *)(uintptr_t)c->source;uint32_t state[8];
 if(!__atomic_exchange_n(&s->lock,1u,__ATOMIC_ACQUIRE)) {
  for(uint32_t i=0;i<16u;++i) {
   uint32_t phase=rmld_poll(s->data);
   if(phase==RMLD_EMPTY || phase==RMLD_FAILED){rmld_retry(s->data);break;}
   if(phase==RMLD_READY)break;
  }
  rmld_status(s->data,state);c->source_phase=state[0];c->cursor=state[5];c->source_error=state[1];
  __atomic_store_n(&s->lock,0u,__ATOMIC_RELEASE);
  if(state[0]==RMLD_READY && c->phase==IDLE)(void)rmlt_io_open(c);
 }
 rmlt_control_step(c,now);__atomic_store_n(&c->lock,0u,__ATOMIC_RELEASE);
}
void rmlt_status_get(const request *frame,reply answer)
{
 if(frame->length!=8u || !frame->data || frame->data[0]!=TOKEN || frame->data[1]!=64u) {
  API(READ_TRAMPOLINE,original_read)(frame,answer);return;
 }
 uint32_t out[17]={64u,MAGIC,2u};transport *c=find_context();
 if(c) {
  out[3]=c->phase;out[4]=owns(c);out[5]=c->error;out[6]=c->last_event;out[7]=c->pending;
  out[8]=net_state();out[9]=c->source_phase;out[10]=c->attempts;out[11]=c->cursor;
  out[12]=c->source_error;out[13]=c->close_ack;out[14]=c->yielded;
  out[15]=*(volatile uint8_t *)(uintptr_t)(BACKEND+12u);out[16]=c->cycle;
 }
 answer(frame,0u,sizeof(out),out);
}
