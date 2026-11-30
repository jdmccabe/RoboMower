"""Data-only uploader endpoint. This server has no mower control or firmware API."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import ipaddress
import socket
import threading
import time
from .onboard_protocol import MAX_PACKET,AuthenticationError,ProtocolError
from .onboard_store import OnboardFull,OnboardConflict
from .collector_link import crc as native_crc
from .collector_protocol import MAX_PACKET as MAX_COLLECTOR_PACKET, MEDIA_TYPE as COLLECTOR_MEDIA_TYPE

MEDIA_TYPE='application/vnd.robomower.onboard-v1'
# Native maintenance runs about every five seconds. Bound both inactivity and
# total request time so legitimate bursts work without unbounded slow workers.
NATIVE_IDLE_SECONDS=15
NATIVE_REQUEST_SECONDS=120

def native_wire_shape(prefix):
    """Passive prefix classification only. Never retain bytes or negotiate."""
    if not prefix:return 'empty'
    if prefix.startswith((b'POST ',b'GET ',b'HEAD ',b'PUT ',b'OPTIONS ')):return 'http_prefix'
    if prefix.startswith(b'\x02\xfd'):return 'native_frame_prefix'
    if prefix.startswith(b'\x16\x03'):return 'tls_prefix'
    return 'other_prefix'

def native_wire_metadata(prefix):
    """Only bounded protocol metadata; never IDs, names, payload or keys."""
    result={'kind':native_wire_shape(prefix)}
    if result['kind']!='native_frame_prefix' or len(prefix)<10:return result
    size=int.from_bytes(prefix[2:4],'little')+4
    valid=12<=size<=4096 and prefix[8] in (0,1) and prefix[9]==native_crc(prefix[1:9])
    result['native_header_valid']=valid
    if not valid:return result
    result.update(frame_bytes=size,control=prefix[8])
    if len(prefix)>=size:
        result['full_frame_valid']=prefix[size-1]==3 and prefix[size-2]==native_crc(prefix[1:size-2])
        if not result['full_frame_valid']:return result
    if len(prefix)>=11:
        result['opcode']=prefix[10]
        if result.get('full_frame_valid') and prefix[8]==0 and prefix[10] in (0,0x14,0x15,0x1a) and len(prefix)>=15 and size>=17:
            endpoint=int.from_bytes(prefix[11:15],'little')
            result['native_internal_endpoint']=endpoint==0x80280202
            result['custom_http_endpoint']=(endpoint&0xffffff80)==0x80280280
        if result.get('full_frame_valid') and prefix[8]==0 and prefix[10] in (0x14,0x1a) and len(prefix)>=19 and size>=22:
            result['target_type']=int.from_bytes(prefix[15:19],'little')
        result['native_payload_http']=prefix[10:].startswith(b'POST ')
    return result

def native_endpoint_announcement(prefix):
    """One complete checksummed unlinked announcement; no endpoint authority."""
    meta=native_wire_metadata(prefix)
    return (meta.get('full_frame_valid') is True and meta.get('frame_bytes')==17
            and prefix[4:9]==bytes(5) and prefix[10]==0 and any(prefix[11:15]))

def receiver_address(bind):
    address=ipaddress.ip_address(bind)
    if address.version!=4 or not(address.is_loopback or any(address in ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))):raise ValueError('Use loopback or an explicit private LAN IPv4 address.')
    return address

def server(bind,port,store,profiles,tls_context=None,*,collector_store=None,collector_profiles=None,native_cleartext=False,native_peer=None,observe=None,native_session=None):
    address=receiver_address(bind)
    if native_peer is not None:
        peer_address=receiver_address(native_peer)
        if not native_cleartext or str(peer_address)!=native_peer or peer_address.is_loopback!=address.is_loopback:
            raise ValueError('Use one canonical native peer in the listener scope.')
    if observe is not None and not callable(observe):raise ValueError('Invalid receiver observer.')
    if native_session is not None and (not native_cleartext or native_peer is None or not callable(native_session)):
        raise ValueError('Native framed delivery requires a scoped data-only listener.')
    def emit(event,**values):
        if observe is not None:
            try:observe(dict(event=event,**values))
            except Exception:pass  # Diagnostics never change durable ACK semantics.
    if native_cleartext and (tls_context is not None or collector_store is None or not collector_profiles):
        raise ValueError('The native transport needs a provisioned collector inbox and no added TLS layer.')
    if not address.is_loopback and tls_context is None and not native_cleartext:raise ValueError('TLS is required before enabling LAN uploads.')
    if not profiles:raise ValueError('Provisioned device profiles are required before listening.')
    class Handler(BaseHTTPRequestHandler):
        protocol_version='HTTP/1.0'
        def setup(self):
            self.request_started=time.monotonic()
            self.request.settimeout(NATIVE_IDLE_SECONDS if native_cleartext else 3);super().setup()
        def handle_one_request(self):
            if native_cleartext:
                try:
                    # Peeking leaves every byte for the unchanged HTTP parser.
                    # Emit only bounded metadata; no packet content or key material.
                    prefix=self.request.recv(64,socket.MSG_PEEK)
                    if prefix.startswith(b'\x02\xfd'):
                        # One tiny native control may cross TCP fragments.
                        # Wait at most250ms, retain nothing and consume nothing.
                        end=time.monotonic()+.25
                        while time.monotonic()<end:
                            width=int.from_bytes(prefix[2:4],'little')+4 if len(prefix)>=4 else 12
                            if len(prefix)>=width or not 12<=width<=64:break
                            time.sleep(.01)
                            prefix=self.request.recv(64,socket.MSG_PEEK)
                    emit('wire_shape',**native_wire_metadata(prefix))
                    if native_session is not None and native_endpoint_announcement(prefix):
                        # MSG_PEEK leaves the entire stream for the existing
                        # fixed data-only protocol, including its image gate.
                        self.close_connection=True
                        native_session(self.request)
                        return
                except (TimeoutError,OSError):
                    emit('wire_shape',kind='no_data')
                    self.close_connection=True
                    return
            super().handle_one_request()
        def log_message(self,*args):pass
        def answer(self,status,body=b'',content='text/plain'):
            self.send_response(status);self.send_header('Content-Type',content);self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store');self.send_header('Connection','close');self.end_headers();self.wfile.write(body)
        def do_GET(self):
            self.answer(200,b'RoboMower onboard upload receiver v1\n') if self.path=='/health' else self.answer(404)
        def do_POST(self):
            native = self.path == '/upload/native-v1' and collector_store is not None and collector_profiles
            if (self.path!='/upload/v1' and not native) or (native_cleartext and not native):self.answer(404);return
            content = COLLECTOR_MEDIA_TYPE if native else MEDIA_TYPE
            maximum = MAX_COLLECTOR_PACKET if native else MAX_PACKET
            if self.headers.get('Transfer-Encoding') is not None or self.headers.get_all('Content-Type',[])!=[content]:self.answer(400);return
            lengths=self.headers.get_all('Content-Length',[])
            if len(lengths)!=1 or not lengths[0].isascii() or not lengths[0].isdigit():self.answer(411);return
            size=int(lengths[0])
            if not 0<size<=maximum:self.answer(413);return
            try:
                if native_cleartext:
                    packet=bytearray()
                    while len(packet)<size:
                        remaining=NATIVE_REQUEST_SECONDS-(time.monotonic()-self.request_started)
                        if remaining<=0:raise TimeoutError('Native upload deadline reached')
                        self.request.settimeout(min(NATIVE_IDLE_SECONDS,remaining))
                        part=self.rfile.read1(min(4096,size-len(packet)))
                        if not part:break
                        packet.extend(part)
                    if time.monotonic()-self.request_started>=NATIVE_REQUEST_SECONDS:
                        raise TimeoutError('Native upload deadline reached')
                    packet=bytes(packet)
                else:packet=self.rfile.read(size)
                if len(packet)!=size:self.answer(400);return
                ack,result=(collector_store.accept(packet,collector_profiles) if native else store.accept(packet,profiles))
                if native:emit('committed',**{key:result[key] for key in ('new_files','new_samples','duplicate_files')})
            except AuthenticationError:emit('rejected',reason='authentication');self.answer(401,b'Upload rejected\n');return
            except OnboardConflict:emit('rejected',reason='conflict');self.answer(409,b'Conflicting source data\n');return
            except ProtocolError:emit('rejected',reason='protocol');self.answer(400,b'Invalid upload\n');return
            except ValueError:emit('rejected',reason='protocol');self.answer(400,b'Invalid upload\n');return
            except (socket.timeout,TimeoutError):emit('rejected',reason='timeout');self.answer(408);return
            except (OnboardFull,OSError):emit('rejected',reason='storage');self.answer(503,b'Upload not committed\n');return
            except Exception:emit('rejected',reason='storage');self.answer(503,b'Upload not committed\n');return
            self.answer(200,ack,content)
    class LimitedServer(ThreadingHTTPServer):
        daemon_threads=True
        request_queue_size=4
        def __init__(self,*args):
            self.workers=threading.BoundedSemaphore(4);self.active=set();self.active_lock=threading.Lock();super().__init__(*args)
        def process_request(self,request,address):
            if native_peer is not None and address[0]!=native_peer:
                emit('rejected_peer');self.shutdown_request(request);return
            if not self.workers.acquire(blocking=False):self.shutdown_request(request);return
            with self.active_lock:self.active.add(request)
            try:super().process_request(request,address)
            except BaseException:
                with self.active_lock:self.active.discard(request)
                self.workers.release();raise
        def server_close(self):
            # An explicit PC service stop must interrupt partial uploads too;
            # otherwise daemon workers could keep their old listener alive.
            with self.active_lock:active=list(self.active)
            for connection in active:
                try:connection.shutdown(socket.SHUT_RDWR)
                except (OSError,ValueError,AttributeError):pass
            super().server_close()
        def process_request_thread(self,request,address):
            secured=request;emit('started')
            try:
                # Handshake belongs to a bounded worker, never the accept loop.
                request.settimeout(3)
                if tls_context:
                    secured=tls_context.wrap_socket(request,server_side=True)
                    with self.active_lock:self.active.discard(request);self.active.add(secured)
                self.finish_request(secured,address)
            except Exception:
                # Failed/closed/slow clients receive no success ACK. Do not
                # print raw data, peer identifiers or authentication material.
                pass
            finally:
                self.shutdown_request(secured)
                with self.active_lock:self.active.discard(request);self.active.discard(secured)
                self.workers.release();emit('finished')
    result=LimitedServer((bind,port),Handler)
    return result
