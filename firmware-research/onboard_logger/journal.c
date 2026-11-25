#include "journal.h"

_Static_assert(sizeof(rml_segment_header)==96,"Segment header padding");
_Static_assert(offsetof(rml_segment_header,crc32)==92,"Segment header CRC offset");
_Static_assert(sizeof(rml_segment_footer)==48,"Segment footer padding");
_Static_assert(offsetof(rml_segment_footer,crc32)==44,"Segment footer CRC offset");

static int equal(const uint8_t *a,const uint8_t *b,unsigned count) {
    uint8_t difference=0;for(unsigned i=0;i<count;i++)difference|=(uint8_t)(a[i]^b[i]);
    return difference==0;
}
static int nonzero(const uint8_t *bytes,unsigned count) {
    uint8_t any=0;for(unsigned i=0;i<count;i++)any|=bytes[i];return any!=0;
}
static int valid_bounds(const rml_segment_header *h) {
    return h&&nonzero(h->device,16)&&nonzero(h->session,16)
        &&h->maximum_records>0&&h->maximum_records<=RML_SEGMENT_MAX_RECORDS;
}
static int valid_scan(const rml_segment_scan *scan) {
    return scan&&valid_bounds(&scan->header)&&scan->count<=scan->header.maximum_records
        &&scan->header.first_sequence<=UINT64_MAX-scan->count&&scan->sealed==0;
}
uint32_t rml_segment_scan_bytes(void){return sizeof(rml_segment_scan);}
int rml_segment_make_header(rml_segment_header *h) {
    if(!valid_bounds(h))return RMLJ_BAD_HEADER;
    h->magic[0]='R';h->magic[1]='M';h->magic[2]='S';h->magic[3]='J';
    h->version=1;h->flags=0;h->header_bytes=sizeof(*h);
    h->record_bytes=sizeof(rml_record);h->reserved=0;
    h->crc32=rml_crc32(h,92);return RMLJ_OK;
}
int rml_segment_begin(rml_segment_scan *scan,const rml_segment_header *h,
    const uint8_t device[16],const uint8_t schema[32]) {
    if(!scan||!device||!schema||!valid_bounds(h)||!equal(h->magic,(const uint8_t *)"RMSJ",4)
        ||h->version!=1||h->flags||h->header_bytes!=96||h->record_bytes!=96||h->reserved
        ||h->crc32!=rml_crc32(h,92)||!equal(h->device,device,16)||!equal(h->schema,schema,32))return RMLJ_BAD_HEADER;
    uint8_t *target=(uint8_t *)&scan->header;const uint8_t *source=(const uint8_t *)h;
    for(unsigned i=0;i<sizeof(*h);i++)target[i]=source[i];
    scan->count=0;scan->payload_crc32=rml_crc32(h,sizeof(*h));
    scan->last_monotonic_ms=0;scan->sealed=0;return RMLJ_OK;
}
int rml_segment_feed(rml_segment_scan *scan,const rml_record *record) {
    if(!valid_scan(scan)||!record)return RMLJ_BAD_RECORD;
    if(scan->count==scan->header.maximum_records)return RMLJ_FULL;
    if(record->sequence!=scan->header.first_sequence+scan->count||record->sequence==UINT64_MAX
        ||(scan->count&&record->monotonic_ms<scan->last_monotonic_ms)
        ||record->reserved_byte||record->reserved_word||(record->flags&~RML_ALLOWED_FLAGS)
        ||record->crc32!=rml_crc32(record,92))return RMLJ_BAD_RECORD;
    scan->payload_crc32=rml_crc32_extend(scan->payload_crc32,record,sizeof(*record));
    scan->count++;scan->last_monotonic_ms=record->monotonic_ms;return RMLJ_OK;
}
int rml_segment_make_footer(const rml_segment_scan *scan,uint64_t next,uint64_t lost,rml_segment_footer *out) {
    if(!valid_scan(scan)||!out||next<scan->header.first_sequence+scan->count||lost>next)return RMLJ_BAD_FOOTER;
    out->magic[0]='R';out->magic[1]='M';out->magic[2]='S';out->magic[3]='F';
    out->version=1;out->flags=0;out->footer_bytes=sizeof(*out);out->count=scan->count;out->reserved=0;
    out->next_sequence=next;out->lost_total=lost;out->last_monotonic_ms=scan->last_monotonic_ms;
    out->payload_crc32=scan->payload_crc32;out->crc32=rml_crc32(out,44);return RMLJ_OK;
}
int rml_segment_verify_footer(rml_segment_scan *scan,const rml_segment_footer *f) {
    if(!valid_scan(scan)||!f||!equal(f->magic,(const uint8_t *)"RMSF",4)
        ||f->version!=1||f->flags||f->footer_bytes!=48||f->reserved||f->count!=scan->count
        ||f->next_sequence<scan->header.first_sequence+scan->count||f->lost_total>f->next_sequence
        ||f->last_monotonic_ms!=scan->last_monotonic_ms||f->payload_crc32!=scan->payload_crc32
        ||f->crc32!=rml_crc32(f,44))return RMLJ_BAD_FOOTER;
    scan->sealed=1;return RMLJ_OK;
}
