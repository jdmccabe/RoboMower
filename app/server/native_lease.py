"""Host-native resource lease held by the process that performs the operation."""
import os
from pathlib import Path
import threading

from .map_locations import LocationError


class NativeFileMutex:
    def __init__(self,path):self.path=Path(path);self.fd=None

    def acquire(self):
        if self.fd is not None:return False
        self.path.parent.mkdir(parents=True,exist_ok=True)
        fd=os.open(self.path,os.O_RDWR|os.O_CREAT|getattr(os,'O_BINARY',0),0o600)
        try:
            if os.fstat(fd).st_size==0:os.write(fd,b'\0')
            os.lseek(fd,0,os.SEEK_SET)
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(fd,msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            os.close(fd);return False
        self.fd=fd;return True

    def release(self):
        if self.fd is None:raise RuntimeError('This process does not hold the native file lease.')
        fd=self.fd;self.fd=None
        try:
            os.lseek(fd,0,os.SEEK_SET)
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(fd,msvcrt.LK_UNLCK,1)
            else:
                import fcntl
                fcntl.flock(fd,fcntl.LOCK_UN)
        finally:os.close(fd)

    def __enter__(self):
        if not self.acquire():raise LocationError('Another process owns the nearby connection.')
        return self

    def __exit__(self,*_):self.release()


class NativeOperationGate:
    """Keep the existing lock API and add durable firmware and OS-file ownership."""
    def __init__(self,thread_lock,jobs,path):
        self.thread_lock=thread_lock;self.jobs=jobs;self.path=Path(path);self.resource=None;self.owner=None

    def locked(self):return self.thread_lock.locked() or self.jobs.busy()

    def acquire(self,blocking=True,timeout=-1):
        if not self.thread_lock.acquire(blocking=blocking,timeout=timeout):return False
        resource=NativeFileMutex(self.path);accepted=False
        try:
            if self.jobs.busy() or not resource.acquire() or self.jobs.busy():return False
            self.resource=resource;self.owner=threading.get_ident();accepted=True;return True
        finally:
            if not accepted:
                if resource.fd is not None:resource.release()
                self.thread_lock.release()

    def release(self):
        if self.resource is None or self.owner!=threading.get_ident():
            raise RuntimeError('This thread does not own the nearby connection.')
        resource=self.resource;self.resource=None;self.owner=None
        try:resource.release()
        finally:self.thread_lock.release()

    def __enter__(self):
        if not self.acquire(blocking=False):raise LocationError('A nearby operation or firmware job is active or unresolved.')
        return self

    def __exit__(self,*_):self.release()
