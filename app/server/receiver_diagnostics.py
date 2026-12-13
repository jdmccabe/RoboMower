"""Diagnose the current PC endpoint only after the commissioned listener failed."""
import errno
import socket

from .collector_http import load_plan


def diagnose_receiver(delivery):
    listener = getattr(delivery, 'http', None)
    if listener is None or listener.status().get('last_error') != 'receiver_setup':
        return
    try:
        profile, _, plan = load_plan(listener.root, protect=listener.protect)
    except Exception:
        listener.update(message='The PC could not validate the Wi-Fi receiver profile, plan or saved image.')
        return

    port = plan['port']
    try:
        # Never listen, accept a connection or change the configured address.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind((profile.bind, port))
    except OSError as error:
        code = getattr(error, 'winerror', None) or error.errno
        if code == 10013:
            detail = 'Windows denied access (10013). Check whether Windows reserved this port.'
        elif code in (10048, errno.EADDRINUSE):
            detail = 'The port is in use. Check for another running copy of RoboMower.'
        elif code in (10049, errno.EADDRNOTAVAIL):
            detail = 'The saved network address is unavailable on this PC.'
        else:
            detail = f'The operating system returned socket error {code}.'
        listener.update(last_error='receiver_bind', message=f'Wi-Fi log receiver blocked on TCP port {port}. {detail}')
    else:
        listener.update(message='Wi-Fi log receiver startup failed. The saved plan and port now pass checks. Check inbox access and restart the PC service.')
