#include "logger.h"

#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error "RML v1 wire records require a little-endian target"
#endif
_Static_assert(sizeof(rml_record)==RML_RECORD_BYTES,"Unexpected record padding");
_Static_assert(offsetof(rml_record,frame_id)==16,"Frame offset differs");
_Static_assert(offsetof(rml_record,flags)==76,"Flag offset differs");
_Static_assert(offsetof(rml_record,crc32)==92,"CRC offset differs");

static void copy_bytes(void *dst,const void *src,size_t n) {
    uint8_t *d=dst;const uint8_t *s=src;
    while(n--)*d++=*s++;
}
static int same_id(const uint8_t *a,const uint8_t *b) {
    uint8_t difference=0;
    for(unsigned i=0;i<16;i++)difference|=(uint8_t)(a[i]^b[i]);
    return difference==0;
}
uint32_t rml_crc32_extend(uint32_t previous,const void *bytes,size_t count) {
    const uint8_t *p=bytes;uint32_t crc=previous^0xffffffffu;
    for(size_t i=0;i<count;i++) {
        crc^=p[i];
        for(unsigned bit=0;bit<8;bit++)crc=(crc>>1)^(0xedb88320u & (0u-(crc&1u)));
    }
    return crc^0xffffffffu;
}
uint32_t rml_crc32(const void *bytes,size_t count){return rml_crc32_extend(0,bytes,count);}
uint32_t rml_state_bytes(void){return sizeof(rml_buffer);}
uint32_t rml_record_bytes(void){return sizeof(rml_record);}
static int valid_state(const rml_buffer *log) {
    return log&&log->slots&&log->capacity&&log->capacity<=RML_MAX_SLOTS
        &&log->head<log->capacity&&log->count<=log->capacity&&log->has_time<=1
        &&log->next_sequence>=log->count&&log->lost_total<=log->next_sequence
        &&log->offered_end<=log->next_sequence;
}

int rml_init(rml_buffer *log,rml_record *storage,uint32_t capacity,const uint8_t session_id[16]) {
    if(!log||!storage||!session_id||capacity==0||capacity>RML_MAX_SLOTS)return RML_BAD_INPUT;
    uint8_t nonzero=0;for(unsigned i=0;i<16;i++)nonzero|=session_id[i];
    if(!nonzero)return RML_BAD_SESSION;
    log->slots=storage;log->capacity=capacity;log->head=0;log->count=0;
    log->next_sequence=0;log->lost_total=0;log->offered_end=0;
    log->last_monotonic_ms=0;log->has_time=0;copy_bytes(log->session_id,session_id,16);
    return RML_OK;
}

int rml_push(rml_buffer *log,const rml_record *sample) {
    if(!valid_state(log)||!sample||sample->flags&~RML_ALLOWED_FLAGS)return RML_BAD_INPUT;
    if(log->has_time&&sample->monotonic_ms<log->last_monotonic_ms)return RML_BAD_TIME;
    if(log->next_sequence==UINT64_MAX)return RML_SEQUENCE_END;
    rml_record record;copy_bytes(&record,sample,sizeof(record));
    record.sequence=log->next_sequence;record.reserved_byte=0;record.reserved_word=0;
    record.crc32=rml_crc32(&record,offsetof(rml_record,crc32));
    if(log->count==log->capacity) {
        log->head=(log->head+1u)%log->capacity;log->count--;log->lost_total++;
    }
    uint32_t index=(log->head+log->count)%log->capacity;
    copy_bytes(&log->slots[index],&record,sizeof(record));log->count++;
    log->last_monotonic_ms=record.monotonic_ms;log->has_time=1;log->next_sequence++;
    return RML_OK;
}

uint32_t rml_copy_batch(rml_buffer *log,rml_record *output,uint32_t maximum) {
    if(!valid_state(log)||!output)return 0;
    uint32_t count=log->count;
    if(maximum<count)count=maximum;
    if(count>RML_MAX_BATCH)count=RML_MAX_BATCH;
    for(uint32_t i=0;i<count;i++) {
        const rml_record *record=&log->slots[(log->head+i)%log->capacity];
        if(record->sequence!=log->next_sequence-log->count+i||record->crc32!=rml_crc32(record,92))return 0;
        copy_bytes(&output[i],record,sizeof(rml_record));
    }
    if(count) {
        uint64_t end=output[count-1].sequence+1;
        if(end>log->offered_end)log->offered_end=end;
    }
    return count;
}

int rml_retire(rml_buffer *log,const uint8_t session_id[16],uint64_t exclusive_end) {
    if(!valid_state(log))return RML_BAD_INPUT;
    if(!session_id||!same_id(log->session_id,session_id))return RML_BAD_SESSION;
    if(exclusive_end>log->offered_end)return RML_UNOFFERED_ACK;
    while(log->count&&log->slots[log->head].sequence<exclusive_end) {
        log->head=(log->head+1u)%log->capacity;log->count--;
    }
    return RML_OK;
}
