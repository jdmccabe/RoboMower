"""New cached C1 trial after verified late-reply/read-only transfer evidence."""
from no_keypad_install import isolated
from storage_reply_wait import bind
from record_json import save

host=isolated('cached_radio_install.py','_waited_cached_radio_installer')
host.PRIVATE=host.ROOT/'private/cached-radio-wait-install-20261119'
host.PLAN=host.PRIVATE/'plan.json'
old_sources=host.sources
host.sources=lambda:tuple(sorted(set(old_sources())|{'waited_cached_radio_install.py','storage_reply_wait.py','test_storage_reply_wait.py'}))
old_adapter=host.adapter


def adapter(run,record):
    runner,kernel=old_adapter(run,record)
    kernel.PassiveSession=bind(kernel.PassiveSession)
    close=kernel.startup.close

    async def verified_close(client,session,current):
        if not (current.get('restart_transmission_begun') and session.stage_sent):
            # The qualified pipeline has already sent its one logout. Observe
            # the role explicitly; do not repeat logout on a lost reply.
            host.require(await session.service(4664,0)==b'\0','Public role unverified before closing current Main link')
            current['last_closed_login_level']='00'
            save(run/'result.json',current)
        await close(client,session,current)

    kernel.startup.close=verified_close
    return runner,kernel


host.adapter=adapter

if __name__=='__main__':raise SystemExit(host.main())
