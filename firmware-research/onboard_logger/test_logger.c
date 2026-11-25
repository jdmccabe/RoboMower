#include "logger.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(int argc,char **argv) {
    rml_buffer log;rml_record slots[4],out[4],sample={0};uint8_t session[16]={1},other[16]={2};
    assert(rml_init(&log,slots,0,session)==RML_BAD_INPUT);
    assert(rml_init(&log,slots,4,(uint8_t[16]){0})==RML_BAD_SESSION);
    assert(rml_init(&log,slots,4,session)==RML_OK);
    assert(rml_crc32("123456789",9)==0xcbf43926u);
    sample.roll_tenths=-123;sample.pitch_tenths=45;sample.wheel_right_mm_s=-200;
    sample.x_mm=-12345;sample.y_mm=67890;sample.accuracy_mm=-1;
    sample.flags=3;sample.blade_rpm=0;sample.reserved_byte=255;sample.reserved_word=0xffffffffu;
    for(unsigned i=0;i<10;i++){sample.monotonic_ms=i*200;assert(rml_push(&log,&sample)==RML_OK);}
    assert(log.count==4&&log.lost_total==6&&log.next_sequence==10);
    assert(rml_retire(&log,session,9)==RML_UNOFFERED_ACK);
    assert(rml_copy_batch(&log,out,4)==4);
    assert(out[0].sequence==6&&out[3].sequence==9&&out[0].roll_tenths==-123);
    assert(out[0].reserved_byte==0&&out[0].reserved_word==0);
    assert(out[0].crc32==rml_crc32(&out[0],92));
    assert(rml_retire(&log,other,8)==RML_BAD_SESSION);
    assert(rml_retire(&log,session,8)==RML_OK&&log.count==2);
    assert(rml_retire(&log,session,8)==RML_OK&&log.count==2);
    sample.monotonic_ms=0;assert(rml_push(&log,&sample)==RML_BAD_TIME);
    assert(log.next_sequence==10&&log.lost_total==6);
    sample.monotonic_ms=2000;sample.flags=0x80000000u;assert(rml_push(&log,&sample)==RML_BAD_INPUT);
    assert(rml_copy_batch(&log,out,1)==1&&out[0].sequence==8);
    assert(rml_retire(&log,session,11)==RML_UNOFFERED_ACK);
    assert(rml_retire(&log,session,10)==RML_OK&&log.count==0);
    sample.flags=0;assert(rml_push(&log,&sample)==RML_OK);
    assert(log.count==1&&log.lost_total==6);
    uint32_t saved_head=log.head;log.head=log.capacity;assert(rml_push(&log,&sample)==RML_BAD_INPUT);log.head=saved_head;
    slots[log.head].x_mm^=1;assert(rml_copy_batch(&log,out,4)==0);slots[log.head].x_mm^=1;
    log.next_sequence=UINT64_MAX;assert(rml_push(&log,&sample)==RML_SEQUENCE_END);
    if(argc==2) {
        FILE *f=fopen(argv[1],"wb");assert(f);
        assert(fwrite(out,sizeof(rml_record),1,f)==1);assert(fclose(f)==0);
    }
    printf("RML_CORE_CHECKS_PASSED record=%u state=%u retained_golden_seq=%llu\n",rml_record_bytes(),rml_state_bytes(),(unsigned long long)out[0].sequence);
    return 0;
}
