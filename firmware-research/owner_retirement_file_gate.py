"""Admission for retiring a causally verified installer, never activating one.

The native routine only resets staging bookkeeping and erases the external
installer header. Canonical connection statuses are independent of this file
operation, as for verified file transfers. Applying FOTA, movement, errors and
unknown states remain blocked.
This module has no hardware entrypoint and adds no RPC permission.
"""
import time
import native_delivery_install as install


def arm(session,state):
    install.admit(state,0,files_only=True)
    install.owner.require(session.identity_verified and session.image_verified
        and session.owned_stage_verified and not session.retire_sent,
        'Exact owner image and unretired causally verified stage required.')
    session.retirement_authorized=True
    session.retire_until=time.monotonic()+5
