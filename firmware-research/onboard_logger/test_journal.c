#include "journal.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(int argc,char **argv) {
    rml_segment_header h={.schema=RML_SCHEMA_BYTES};rml_segment_scan scan;
    rml_segment_footer f;rml_record rows[8]={{0}};
    for(unsigned i=0;i<16;i++){h.device[i]=(uint8_t)(i+1);h.session[i]=(uint8_t)(i+17);}
    h.number=7;h.first_sequence=10;h.maximum_records=8;
    assert(rml_segment_make_header(&h)==RMLJ_OK);
    assert(rml_segment_begin(&scan,&h,h.device,h.schema)==RMLJ_OK);
    for(unsigned i=0;i<8;i++){
        rows[i].sequence=10+i;rows[i].monotonic_ms=i*200;rows[i].x_mm=-(int32_t)i;
        rows[i].crc32=rml_crc32(&rows[i],92);
        assert(rml_segment_feed(&scan,&rows[i])==RMLJ_OK);
    }
    assert(rml_segment_feed(&scan,&rows[0])==RMLJ_FULL);
    assert(rml_segment_make_footer(&scan,20,4,&f)==RMLJ_OK);
    assert(rml_segment_make_footer(&scan,17,4,&f)==RMLJ_BAD_FOOTER);
    f.crc32^=1;assert(rml_segment_verify_footer(&scan,&f)==RMLJ_BAD_FOOTER);f.crc32^=1;
    assert(rml_segment_verify_footer(&scan,&f)==RMLJ_OK);
    assert(rml_segment_feed(&scan,&rows[0])==RMLJ_BAD_RECORD);
    assert(rml_segment_begin(&scan,&h,h.device,h.schema)==RMLJ_OK);
    rows[0].crc32^=1;assert(rml_segment_feed(&scan,&rows[0])==RMLJ_BAD_RECORD);rows[0].crc32^=1;
    assert(scan.count==0);assert(rml_segment_feed(&scan,&rows[0])==RMLJ_OK);
    assert(rml_segment_feed(&scan,&rows[0])==RMLJ_BAD_RECORD);
    h.crc32^=1;assert(rml_segment_begin(&scan,&h,h.device,h.schema)==RMLJ_BAD_HEADER);h.crc32^=1;
    assert(rml_crc32_extend(rml_crc32("1234",4),"56789",5)==0xcbf43926u);
    if(argc==2){
        FILE *file=fopen(argv[1],"wb");assert(file);
        assert(fwrite(&h,sizeof(h),1,file)==1);
        assert(fwrite(rows,sizeof(rows),1,file)==1);
        assert(fwrite(&f,sizeof(f),1,file)==1);assert(fclose(file)==0);
    }
    printf("RML_JOURNAL_CHECKS_PASSED header=%u footer=%u scan=%u\n",
        (unsigned)sizeof(h),(unsigned)sizeof(f),rml_segment_scan_bytes());
    return 0;
}
