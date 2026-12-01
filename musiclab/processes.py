"""Keep Windows venv launchers and their real Python children together."""
import os,signal,subprocess

if os.name=='nt':
    import ctypes
    from ctypes import wintypes
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    class Basic(ctypes.Structure):
        _fields_=[('processTime',ctypes.c_longlong),('jobTime',ctypes.c_longlong),('flags',wintypes.DWORD),('minWorking',ctypes.c_size_t),('maxWorking',ctypes.c_size_t),('active',wintypes.DWORD),('affinity',ctypes.c_size_t),('priority',wintypes.DWORD),('scheduling',wintypes.DWORD)]
    class IO(ctypes.Structure):_fields_=[(n,ctypes.c_ulonglong) for n in ['readOps','writeOps','otherOps','readBytes','writeBytes','otherBytes']]
    class Extended(ctypes.Structure):_fields_=[('basic',Basic),('io',IO),('processMemory',ctypes.c_size_t),('jobMemory',ctypes.c_size_t),('peakProcess',ctypes.c_size_t),('peakJob',ctypes.c_size_t)]
    kernel.CreateJobObjectW.argtypes=[ctypes.c_void_p,wintypes.LPCWSTR];kernel.CreateJobObjectW.restype=wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes=[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD];kernel.SetInformationJobObject.restype=wintypes.BOOL
    kernel.AssignProcessToJobObject.argtypes=[wintypes.HANDLE,wintypes.HANDLE];kernel.AssignProcessToJobObject.restype=wintypes.BOOL
    kernel.TerminateJobObject.argtypes=[wintypes.HANDLE,wintypes.UINT];kernel.TerminateJobObject.restype=wintypes.BOOL
    kernel.CloseHandle.argtypes=[wintypes.HANDLE];kernel.CloseHandle.restype=wintypes.BOOL

class ManagedProcess:
    def __init__(self,args,**kwargs):
        self.job=None
        if os.name=='nt':
            self.job=kernel.CreateJobObjectW(None,None)
            info=Extended();info.basic.flags=0x2000 # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not self.job or not kernel.SetInformationJobObject(self.job,9,ctypes.byref(info),ctypes.sizeof(info)):
                self.close();raise ctypes.WinError(ctypes.get_last_error())
            kwargs['creationflags']=subprocess.CREATE_NO_WINDOW
        else:kwargs['start_new_session']=True
        try:
            self.process=subprocess.Popen(args,**kwargs)
            if self.job and not kernel.AssignProcessToJobObject(self.job,int(self.process._handle)):
                self.process.kill();self.process.wait();raise ctypes.WinError(ctypes.get_last_error())
        except Exception:self.close();raise
    @property
    def pid(self):return self.process.pid
    def poll(self):return self.process.poll()
    def wait(self):
        try:return self.process.wait()
        finally:self.close()
    def terminate(self):
        if self.job:kernel.TerminateJobObject(self.job,1)
        elif os.name!='nt' and self.poll() is None:os.killpg(self.process.pid,signal.SIGTERM)
        elif self.poll() is None:self.process.terminate()
    def close(self):
        if self.job:kernel.CloseHandle(self.job);self.job=None
