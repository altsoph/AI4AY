"""One writer/queue per library, even when launched on different ports."""
import os

class InstanceLock:
    def __init__(self,data):
        data.mkdir(parents=True,exist_ok=True);self.handle=(data/'.server.lock').open('a+b')
        try:
            self.handle.seek(0,2)
            if self.handle.tell()==0:self.handle.write(b'0');self.handle.flush()
            self.handle.seek(0)
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(self.handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            self.handle.close();raise SystemExit('This library is already open in another MusicLab server. Reuse its address or choose a separate --data folder.')
    def close(self):self.handle.close()
