#ifndef RML_HTTP_RAW_SDK_H
#define RML_HTTP_RAW_SDK_H
#include <stdint.h>
/* Pinned Main112.3 raw-link primitives. These do NOT reserve or open a TCP
 * socket. The caller must separately own its native network role, serialize
 * link operations, and restore that reservation. No registration/auth/RPC API.
 * The receive wrapper is called synchronously inside the native RAW callback,
 * while its validated frame is still at the head of the native receive queue. */
int rmlr_register(uint32_t callback);
int rmlr_select(uint32_t link,uint32_t callback);
int rmlr_send(uint32_t link,uint32_t callback,const uint8_t *data,uint32_t size);
/* >=0 bytes copied; -1 owned bad frame consumed; -2 unowned frame untouched. */
int rmlr_receive(uint32_t link,uint32_t callback,uint8_t *out,uint32_t capacity);
int rmlr_close(uint32_t link,uint32_t callback);
#endif
