"""Record bounded authentication progress without challenges or signatures.

This adapter changes no packet, timeout, retry or authentication decision.
"""
from datetime import datetime, timezone
import struct


def session_with_progress(parent, record, persist):
    class AuthProgress(parent):
        async def service(self, major, minor, data=b''):
            if major != 4664 or minor not in (0, 10, 11, 15, 22):
                return await super().service(major, minor, data)
            rows = record.setdefault('service_auth_progress', [])
            if len(rows) >= 32:
                raise RuntimeError('Authentication progress budget exceeded')
            row = dict(operation=f'{major}/{minor}', request_bytes=len(data),
                       started_at=datetime.now(timezone.utc).isoformat(), response_known=False)
            rows.append(row)
            persist()
            try:
                body = await super().service(major, minor, data)
                row.update(response_known=True, response_bytes=len(body))
                if minor == 22 and len(body) == 16:
                    row['remaining_service_attempts'] = struct.unpack('<4I', body)[1]
                return body
            except BaseException as error:
                row['error_type'] = type(error).__name__
                raise
            finally:
                row['finished_at'] = datetime.now(timezone.utc).isoformat()
                persist()

    return AuthProgress
