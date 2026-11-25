#ifndef RML_JOURNAL_H
#define RML_JOURNAL_H
#include "logger.h"

#define RML_SEGMENT_MAX_RECORDS 256u

typedef struct {
    uint8_t magic[4], version, flags;
    uint16_t header_bytes;
    uint8_t device[16], session[16], schema[32];
    uint16_t record_bytes, reserved;
    uint32_t number;
    uint64_t first_sequence;
    uint32_t maximum_records, crc32;
} rml_segment_header;

typedef struct {
    uint8_t magic[4], version, flags;
    uint16_t footer_bytes;
    uint32_t count, reserved;
    uint64_t next_sequence, lost_total, last_monotonic_ms;
    uint32_t payload_crc32, crc32;
} rml_segment_footer;

typedef struct {
    rml_segment_header header;
    uint32_t count, payload_crc32;
    uint64_t last_monotonic_ms;
    uint8_t sealed;
} rml_segment_scan;

enum { RMLJ_OK=0, RMLJ_BAD_HEADER=1, RMLJ_BAD_RECORD=2,
       RMLJ_BAD_FOOTER=3, RMLJ_FULL=4 };

/* Format/scanner only: no file operations, durability, allocation or deletion.
 * Feed exact bytes in order. Stop at the first failed/partial record. Never
 * append to a recovered file. Without a verified footer, final counters are
 * unknown; upload the complete prefix with COUNTERS_UNCERTAIN (wire bit 0).
 * Native I/O must commit durably before retiring any RAM records.
 */
int rml_segment_make_header(rml_segment_header *header);
int rml_segment_begin(rml_segment_scan *scan, const rml_segment_header *header,
    const uint8_t expected_device[16], const uint8_t expected_schema[32]);
int rml_segment_feed(rml_segment_scan *scan, const rml_record *record);
int rml_segment_make_footer(const rml_segment_scan *scan, uint64_t next_sequence,
    uint64_t lost_total, rml_segment_footer *footer);
int rml_segment_verify_footer(rml_segment_scan *scan, const rml_segment_footer *footer);
uint32_t rml_segment_scan_bytes(void);
#endif
