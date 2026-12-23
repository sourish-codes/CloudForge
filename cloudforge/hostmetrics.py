"""Portable best-effort host metrics. Missing readings are explicitly null."""
import ctypes, os, shutil, sys
from pathlib import Path

class HostMetrics:
    def __init__(self,path):
        self.path=Path(path).resolve();self.previous=None
    @staticmethod
    def cpu():
        try:
            if sys.platform=="win32":
                from ctypes import wintypes
                idle,kernel,user=wintypes.FILETIME(),wintypes.FILETIME(),wintypes.FILETIME()
                if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle),ctypes.byref(kernel),ctypes.byref(user)):return None
                val=lambda t:(int(t.dwHighDateTime)<<32)|int(t.dwLowDateTime)
                return val(idle),val(kernel)+val(user)
            if sys.platform.startswith("linux"):
                with open("/proc/stat",encoding="ascii") as f:parts=[int(x) for x in f.readline().split()[1:9]]
                return parts[3]+parts[4],sum(parts)
        except (OSError,AttributeError,ValueError,IndexError):pass
        return None
    @staticmethod
    def memory():
        try:
            if sys.platform=="win32":
                class MEM(ctypes.Structure):
                    _fields_=[("length",ctypes.c_ulong),("load",ctypes.c_ulong),("total",ctypes.c_ulonglong),("avail",ctypes.c_ulonglong),("page",ctypes.c_ulonglong),("avail_page",ctypes.c_ulonglong),("virtual",ctypes.c_ulonglong),("avail_virtual",ctypes.c_ulonglong),("extended",ctypes.c_ulonglong)]
                m=MEM();m.length=ctypes.sizeof(m)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) and m.total:return 100*(1-m.avail/m.total)
            if sys.platform.startswith("linux"):
                with open("/proc/meminfo",encoding="ascii") as f: m={a.split(":")[0]:int(a.split()[1]) for a in f if a.split()[0] in ("MemTotal:","MemAvailable:")}
                return 100*(1-m["MemAvailable"]/m["MemTotal"])
        except (OSError,AttributeError,ValueError,KeyError,ZeroDivisionError):pass
        return None
    def sample(self):
        current=self.cpu();cpu=None
        if current is not None and self.previous is not None:
            i,t=current[0]-self.previous[0],current[1]-self.previous[1]
            if t>0:cpu=round(max(0,min(100,100*(1-i/t))),1)
        self.previous=current
        memory=self.memory()
        try:
            d=shutil.disk_usage(self.path);disk=round(100*d.used/d.total,1)
        except (OSError,ZeroDivisionError):disk=None
        return {"cpu_percent":cpu,"memory_percent":None if memory is None else round(memory,1),"disk_percent":disk}
