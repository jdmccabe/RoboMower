#ifndef RML_HTTP_DELIVERY_H
#define RML_HTTP_DELIVERY_H
#include "native_delivery.h"

/* All I/O callbacks are nonblocking and refer only to the caller's owned
 * socket. This component cannot authenticate, stage firmware, or issue RPCs.
 * Binding these callbacks to the mower driver is a separate qualification. */
typedef struct {
    void *context;
    int (*open)(void *context); /* One attempt: 1 accepted, -1 refused. */
    int (*connected)(void *context); /* 0 pending, 1 connected, -1 failed. */
    int (*write)(void *context,const uint8_t *data,uint32_t size);
    int (*read)(void *context,uint8_t *data,uint32_t capacity);
    void (*close)(void *context);
} rmlh_io;

enum { RMLH_SOURCE=1,RMLH_CONNECT,RMLH_HEADER,RMLH_BODY,RMLH_REPLY,RMLH_WAIT };
size_t rmlh_context_bytes(void);
int rmlh_init(void *context,void *delivery_context,const rmlh_io *io);
/* One bounded source/I/O action per call. now is the native uint32 ms clock. */
uint32_t rmlh_step(void *context,uint32_t now);
void rmlh_stop(void *context);
void rmlh_status(const void *context,uint32_t output[6]);
#endif
