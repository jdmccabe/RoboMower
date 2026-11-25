"""Smaller serialized reads of a fixed signed worker pair; no retries or writes."""
import asyncio
from hashlib import sha256
from pathlib import PurePosixPath
import re
import struct

from owner_inert_stage import checked_rpc
from ram_flash_host import keep_awake

CHUNK = 512
PAUSE_SECONDS = 0.02


def require(value, message):
    if not value:
        raise RuntimeError(message)


async def verify_files(session, files, record, persist):
    require(len(files) == 2 and all(re.fullmatch(r'cxu-[0-9a-f]{16}\.(bin|sig)', name) for name in files),
            'Only a fixed signed worker pair may be read')
    payloads = [name for name in files if name.endswith('.bin')]
    require(len(payloads) == 1 and str(PurePosixPath(payloads[0]).with_suffix('.sig')) in files
            and len(files[payloads[0]]) == 266240
            and len(files[str(PurePosixPath(payloads[0]).with_suffix('.sig'))]) == 256,
            'Exact fixed worker and RSA2048 signature sizes required')
    record['file_readbacks'], record['readback_progress'] = [], []
    for name, expected in files.items():
        progress = dict(name=name, expected_bytes=len(expected), verified_bytes=0, closed=False,
                        chunk_limit=CHUNK, pause_seconds=PAUSE_SECONDS, chunks=0)
        record['readback_progress'].append(progress)
        handle = await checked_rpc(session, 4826, 2, b'\0\1\0\0\0'+name.encode()+b'\0')
        require(len(handle) == 4, 'Read-open handle differs')
        received = bytearray()
        primary = None
        persist()
        try:
            while len(received) < len(expected):
                if progress['chunks'] % 128 == 0:
                    await keep_awake(session)
                count = min(CHUNK, len(expected)-len(received))
                last = progress['last_read'] = dict(offset=len(received), requested=count, response_received=False)
                result, body = await session.rpc(4826, 4, handle+struct.pack('<I', count))
                last.update(response_received=True, native_result=result, reply_bytes=len(body),
                            returned=struct.unpack_from('<I', body)[0] if len(body) >= 4 else None)
                require(result == 0 and len(body) == count+4 and last['returned'] == count
                        and body[4:] == expected[len(received):len(received)+count],
                        'Exact signed-file readback differs')
                received.extend(body[4:])
                progress.update(verified_bytes=len(received), chunks=progress['chunks']+1)
                if progress['chunks'] % 32 == 0:
                    persist()
                await asyncio.sleep(PAUSE_SECONDS)
            progress['eof_checked'] = False
            require(await checked_rpc(session, 4826, 4, handle+struct.pack('<I', 1)) == bytes(4),
                    'Unexpected trailing file bytes')
            progress['eof_checked'] = True
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                require(await checked_rpc(session, 4826, 3, handle) == b'', 'Read close failed')
                progress['closed'] = True
            except Exception as error:
                progress['close_error'] = type(error).__name__+': '+str(error)
                if primary is None:
                    raise
            finally:
                persist()
        record['file_readbacks'].append(dict(name=name, bytes=len(received), sha256=sha256(received).hexdigest()))
        persist()
