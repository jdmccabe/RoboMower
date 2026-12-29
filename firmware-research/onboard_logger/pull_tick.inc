/* Replacement for the maintenance tick in the sealed reconnect client.
 * The existing PC reader already polls the source once per read request.
 * Never select, read, close, retry or prepare a file in the sampler.
 * A fresh session checks retained data even if the last boot died mid-file.
 * In steady state, offer a session three samples AFTER each flush request.
 * A missed slot can catch up after one minute. The normal cooldown, socket
 * ownership and unresolved-operation checks in rmlt_io_open still apply.
 */
void rmlt_tick(uint32_t cycle)
{
    if(!cycle)return;
    transport *c=rmlt_context();
    if(!c || __atomic_exchange_n(&c->lock,1u,__ATOMIC_ACQUIRE))return;
    c->cycle=cycle;
    uint32_t now=API(0x0803e9b0u,one)(0u);
    rmlt_control_step(c,now);
    source_context *s=(source_context *)(uintptr_t)c->source;
    if(!__atomic_exchange_n(&s->lock,1u,__ATOMIC_ACQUIRE)){
        uint32_t state[8];
        rmld_status(s->data,state);
        c->source_phase=state[0];c->cursor=state[5];c->source_error=state[1];
        __atomic_store_n(&s->lock,0u,__ATOMIC_RELEASE);
        uint32_t elapsed=now-c->started;
        if(c->phase==IDLE && (!c->attempts || elapsed>=60000u ||
           (cycle%12u==4u && elapsed>=25000u))) (void)rmlt_io_open(c);
    }
    rmlt_control_step(c,now);
    __atomic_store_n(&c->lock,0u,__ATOMIC_RELEASE);
}
