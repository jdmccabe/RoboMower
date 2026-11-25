#ifndef RML_NATIVE_DELIVERY_H
#define RML_NATIVE_DELIVERY_H
#include "native_file.h"

enum { RMLD_SELECT=1,RMLD_LOAD,RMLD_READY,RMLD_EMPTY,RMLD_FAILED };
typedef struct {
    /* Read only the fixed channel8 profile's saved native files. A negative
     * select means try again later; zero means no next closed file exists. */
    int (*select)(void *context,uint32_t after,uint32_t *number,uint32_t *size);
    int (*read)(void *context,uint32_t number,uint32_t offset,uint8_t *out,uint32_t capacity,uint32_t *copied);
    void (*close)(void *context);
    void *context;
} rmld_source;
typedef struct {
    const uint8_t *device,*key;
    uint32_t serial;
} rmld_config;

size_t rmld_context_bytes(void);
int rmld_init(void *context,const rmld_config *config,const rmld_source *source);
uint32_t rmld_poll(void *context);
size_t rmld_copy(const void *context,uint32_t offset,uint8_t *out,size_t capacity);
int rmld_acknowledge(void *context,const uint8_t *ack,size_t size);
void rmld_retry(void *context);
void rmld_status(const void *context,uint32_t output[8]);
#endif
