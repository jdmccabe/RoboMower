"""Automatic receiver runtime for the already-qualified native image format.

The base module's image/plan checks remain sealed to the firmware artifacts.
Session lifetime and PC diagnostics can change independently of those bytes.
No Bluetooth, login, firmware writer, settings or motion command is exposed.
"""
from datetime import datetime,timezone
import socket

from .collector_listener import CollectorListener as SealedListener,IMAGE,PLAN,commission,load_plan
from .collector_link import DataLink,deliver


class ObservedDataLink(DataLink):
    """Expose bounded progress counters, never packet bodies or credentials."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.phase='created';self.last_operation=None;self.hash_replies=0

    def handshake(self):
        self.phase='link_open';super().handshake();self.phase='link_ready'

    def verify(self,*args):
        self.phase='image_verification';super().verify(*args);self.phase='image_verified'

    def packet(self):
        self.phase='saved_log_read';return super().packet()

    def acknowledge(self,*args):
        self.phase='saved_log_ack';return super().acknowledge(*args)

    def close(self):
        self.phase='link_close';super().close();self.phase='completed'

    def _rpc(self,major,minor,arguments):
        self.last_operation=[major,minor]
        result=super()._rpc(major,minor,arguments)
        if (major,minor)==(5826,1):self.hash_replies+=1
        return result

    def diagnostic(self):
        return dict(phase=self.phase,last_operation=self.last_operation,
            image_verified=self.image_verified,hash_replies=self.hash_replies,
            requests=self.requests,received_bytes=self.received,sent_bytes=self.sent,
            received_frames=self.frames,deferred_registrations=len(self.deferred_backend_requests),
            source_status=self.source_status)


class CollectorListener(SealedListener):
    def __init__(self,root,*,protect=None):
        super().__init__(root,protect=protect)
        self.update(connections=0,completed_connections=0,last_connection_at=None,
                    rejected_peer_connections=0,last_rejected_peer_at=None,
                    last_completed_at=None,last_session_files=0,last_session_empty=None,last_source_status=None,
                    last_session_diagnostic=None,last_failure=None)

    def serve(self,profile,image,peer,store,profiles):
        self.ready.set()
        try:
            while not self.stop.is_set():
                try:
                    connection,remote = self.listener.accept()
                except socket.timeout:
                    continue
                with connection:
                    if remote[0] != peer:
                        self.update(rejected_peer_connections=self.status()['rejected_peer_connections']+1,
                                    last_rejected_peer_at=datetime.now(timezone.utc).isoformat())
                        continue
                    self.update(state='receiving',message='Receiving onboard logs over Wi-Fi.',
                                connections=self.status()['connections']+1,
                                last_connection_at=datetime.now(timezone.utc).isoformat())
                    link=None
                    try:
                        # One file fits the public Main session while the
                        # separate, unsupported server request stays unanswered.
                        link = ObservedDataLink(connection,seconds=25,stop=self.stop,defer_backend_registration=True)
                        result = deliver(link,profile.serial,image,store,profiles,max_files=1)
                        at = datetime.now(timezone.utc).isoformat(); current = self.status()
                        self.update(state='waiting',message='Waiting for the mower to upload saved logs.',last_error=None,
                                    session_files=current['session_files']+result['files'],
                                    session_samples=current['session_samples']+result['new_samples'],
                                    last_received_at=at if result['files'] else current['last_received_at'],
                                    completed_connections=current['completed_connections']+1,last_completed_at=at,
                                    last_session_files=result['files'],last_session_empty=result['empty'],
                                    last_source_status=link.source_status,last_session_diagnostic=link.diagnostic())
                    except Exception as error:
                        # Durable inbox data survives an interrupted ACK. Never
                        # reveal raw packets or issue control retries here.
                        failure=dict(at=datetime.now(timezone.utc).isoformat(),error_type=type(error).__name__,
                                     progress=link.diagnostic() if link is not None else None)
                        self.update(state='waiting',last_error='transfer_incomplete',last_failure=failure,
                                    message='Transfer interrupted. Saved logs will be checked when the mower reconnects.')
        except OSError:
            if not self.stop.is_set():
                self.update(state='blocked',message='The onboard receiver stopped unexpectedly.',last_error='listener_closed')
        finally:
            self.listener.close()
            if self.stop.is_set(): self.update(state='stopped',message='Onboard receiver stopped.')
