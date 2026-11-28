/* Direct saved-file HTTP delivery. Reuses existing RMCF authentication and
 * durable RMCA acknowledgements. No encryption, allocator, vendor registration,
 * management RPC, configuration write, or motion operation. */
#include "http_delivery.h"
#include <string.h>

#define HEADER_CAP 256u
#define RESPONSE_CAP 768u
#define RESPONSE_HEADER_CAP 512u
#define FRAGMENT 256u
#define ATTEMPT_MS 120000u
#define IDLE_MS 5000u

typedef struct {
    void *delivery;
    rmlh_io io;
    uint32_t phase,opened,started,wait_started,wait_ms,failures;
    uint32_t number,total,position,header_size,received,response_header;
    uint32_t completed,last_error,stopped;
    uint8_t header[HEADER_CAP],fragment[FRAGMENT],response[RESPONSE_CAP];
} http_delivery;

size_t rmlh_context_bytes(void) { return sizeof(http_delivery); }

static void close_owned(http_delivery *s)
{
    if(s->opened){s->opened=0;s->io.close(s->io.context);}
}

int rmlh_init(void *context,void *delivery_context,const rmlh_io *io)
{
    if(!context || !delivery_context || !io || !io->open || !io->connected ||
       !io->write || !io->read || !io->close)return 0;
    http_delivery *s=context;memset(s,0,sizeof(*s));
    s->delivery=delivery_context;s->io=*io;s->phase=RMLH_SOURCE;return 1;
}

static uint32_t append(uint8_t *out,uint32_t used,const char *text)
{
    while(*text && used<HEADER_CAP)out[used++]=(uint8_t)*text++;
    return *text?HEADER_CAP+1u:used;
}

static int request_header(http_delivery *s)
{
    uint8_t digits[10];uint32_t number=s->total,count=0;
    do{digits[count++]=(uint8_t)('0'+number%10u);number/=10u;}while(number);
    uint32_t used=append(s->header,0u,"POST /upload/native-v1 HTTP/1.0\r\nHost: robomower\r\nContent-Type: application/vnd.robomower.collector-v1\r\nContent-Length: ");
    if(used>HEADER_CAP-count)return 0;
    while(count)s->header[used++]=digits[--count];
    used=append(s->header,used,"\r\nConnection: close\r\n\r\n");
    if(used>HEADER_CAP)return 0;
    s->header_size=used;return 1;
}

static void wait_for(http_delivery *s,uint32_t now,uint32_t delay)
{
    s->wait_started=now;s->wait_ms=delay;s->phase=RMLH_WAIT;
}

static void failed(http_delivery *s,uint32_t now,uint32_t error)
{
    close_owned(s);s->last_error=error;
    if(s->failures<5u)++s->failures;
    uint32_t delay=5000u<<(s->failures-1u);
    if(delay>60000u)delay=60000u;
    /* READY preserves the exact pending packet across lost ACKs. */
    rmld_retry(s->delivery);wait_for(s,now,delay);
}

static uint8_t lower(uint8_t c)
{
    return c>='A' && c<='Z'?(uint8_t)(c+('a'-'A')):c;
}

static int equal(const uint8_t *raw,uint32_t size,const char *text)
{
    uint32_t i=0;
    while(text[i]){if(i>=size || lower(raw[i])!=lower((uint8_t)text[i]))return 0;++i;}
    return i==size;
}

/* Return 0 for incomplete headers, 1 for accepted framing, -1 for rejection.
 * No status line or HTTP header is trusted as a durable acknowledgement. */
static int response_header(http_delivery *s)
{
    uint32_t end=0;
    for(uint32_t i=3u;i<s->received;++i)
        if(s->response[i-3u]=='\r' && s->response[i-2u]=='\n' &&
           s->response[i-1u]=='\r' && s->response[i]=='\n'){end=i+1u;break;}
    if(!end)return s->received>=RESPONSE_HEADER_CAP?-1:0;
    if(end>RESPONSE_HEADER_CAP)return -1;
    uint32_t line=0;
    while(line+1u<end && !(s->response[line]=='\r' && s->response[line+1u]=='\n'))++line;
    if(line<12u || line>64u || memcmp(s->response,"HTTP/1.",7u)!=0 ||
       (s->response[7]!='0' && s->response[7]!='1') ||
       memcmp(s->response+8u," 200",4u)!=0 || (line>12u && s->response[12]!=' '))return -1;
    for(uint32_t i=0;i<line;++i)if(s->response[i]<32u || s->response[i]>126u)return -1;
    uint32_t at=line+2u,lengths=0,types=0;
    while(at<end-2u) {
        uint32_t next=at;
        while(next+1u<end && !(s->response[next]=='\r' && s->response[next+1u]=='\n'))++next;
        if(next+1u>=end || next==at || s->response[at]<=32u)return -1;
        uint32_t colon=at;
        while(colon<next && s->response[colon]!=':') {
            uint8_t c=s->response[colon];
            if(!((c>='A' && c<='Z') || (c>='a' && c<='z') ||
                 (c>='0' && c<='9') || c=='-'))return -1;
            ++colon;
        }
        if(colon==next)return -1;
        uint32_t begin=colon+1u,last=next;
        while(begin<last && (s->response[begin]==' ' || s->response[begin]=='\t'))++begin;
        while(last>begin && (s->response[last-1u]==' ' || s->response[last-1u]=='\t'))--last;
        for(uint32_t i=begin;i<last;++i)
            if((s->response[i]<32u && s->response[i]!='\t') || s->response[i]>126u)return -1;
        if(equal(s->response+at,colon-at,"Transfer-Encoding"))return -1;
        if(equal(s->response+at,colon-at,"Content-Length")) {
            if(++lengths!=1u || !equal(s->response+begin,last-begin,"140"))return -1;
        }
        if(equal(s->response+at,colon-at,"Content-Type")) {
            if(++types!=1u || !equal(s->response+begin,last-begin,
                "application/vnd.robomower.collector-v1"))return -1;
        }
        at=next+2u;
    }
    if(at!=end-2u || lengths!=1u || types!=1u)return -1;
    s->response_header=end;return 1;
}

uint32_t rmlh_step(void *context,uint32_t now)
{
    http_delivery *s=context;
    if(s->stopped)return s->phase;
    if(s->phase==RMLH_WAIT) {
        if((uint32_t)(now-s->wait_started)<s->wait_ms)return s->phase;
        s->phase=RMLH_SOURCE;
    }
    if(s->opened && (uint32_t)(now-s->started)>=ATTEMPT_MS){failed(s,now,1u);return s->phase;}
    if(s->phase==RMLH_SOURCE) {
        uint32_t phase=rmld_poll(s->delivery),state[8];rmld_status(s->delivery,state);
        if(phase==RMLD_EMPTY){rmld_retry(s->delivery);wait_for(s,now,IDLE_MS);}
        else if(phase==RMLD_FAILED)failed(s,now,2u);
        else if(phase==RMLD_READY) {
            s->number=state[2];s->total=state[6];s->position=s->received=s->response_header=0;
            if(!s->total || s->total>RMLN_PACKET_LIMIT || !request_header(s))failed(s,now,3u);
            else if(s->io.open(s->io.context)!=1)failed(s,now,4u);
            else{s->opened=1;s->started=now;s->phase=RMLH_CONNECT;}
        }
    } else if(s->phase==RMLH_CONNECT) {
        int result=s->io.connected(s->io.context);
        if(result<0 || result>1)failed(s,now,5u);
        else if(result==1){s->position=0;s->phase=RMLH_HEADER;}
    } else if(s->phase==RMLH_HEADER || s->phase==RMLH_BODY) {
        const uint8_t *data;uint32_t count;
        if(s->phase==RMLH_HEADER){count=s->header_size-s->position;data=s->header+s->position;}
        else{count=(uint32_t)rmld_copy(s->delivery,s->position,s->fragment,FRAGMENT);data=s->fragment;}
        if(!count || count>FRAGMENT){failed(s,now,6u);return s->phase;}
        int sent=s->io.write(s->io.context,data,count);
        if(sent<0 || (uint32_t)sent>count)failed(s,now,7u);
        else {
            s->position+=(uint32_t)sent;
            if(s->phase==RMLH_HEADER && s->position==s->header_size){s->position=0;s->phase=RMLH_BODY;}
            else if(s->phase==RMLH_BODY && s->position==s->total){s->phase=RMLH_REPLY;}
        }
    } else if(s->phase==RMLH_REPLY) {
        uint32_t count=RESPONSE_CAP-s->received;if(count>FRAGMENT)count=FRAGMENT;
        if(!count){failed(s,now,8u);return s->phase;}
        int got=s->io.read(s->io.context,s->response+s->received,count);
        if(got<0 || (uint32_t)got>count){failed(s,now,9u);return s->phase;}
        s->received+=(uint32_t)got;
        if(!s->response_header) {
            int parsed=response_header(s);
            if(parsed<0){failed(s,now,10u);return s->phase;}
            if(!parsed)return s->phase;
        }
        uint32_t expected=s->response_header+RMLN_ACK_BYTES;
        if(s->received>expected){failed(s,now,11u);return s->phase;}
        if(s->received==expected) {
            uint32_t state[8];
            int accepted=rmld_acknowledge(s->delivery,s->response+s->response_header,RMLN_ACK_BYTES);
            rmld_status(s->delivery,state);
            if(!accepted || state[0]!=RMLD_SELECT || state[5]!=s->number || state[7]!=1u)failed(s,now,12u);
            else{close_owned(s);++s->completed;s->last_error=s->failures=0;wait_for(s,now,0u);}
        }
    }
    return s->phase;
}

void rmlh_stop(void *context)
{
    http_delivery *s=context;close_owned(s);s->stopped=1;
}

void rmlh_status(const void *context,uint32_t output[6])
{
    const http_delivery *s=context;
    output[0]=s->phase;output[1]=s->completed;output[2]=s->last_error;
    output[3]=s->failures;output[4]=s->opened;output[5]=s->number;
}
