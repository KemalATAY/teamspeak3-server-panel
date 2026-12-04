"""Sample host resources on demand, at most once every five seconds."""
import os
from pathlib import Path
import shutil
import threading
import time


class Resources:
    def __init__(self, disk, proc=Path('/proc')):
        self.disk, self.proc = Path(disk), Path(proc)
        self.lock = threading.Lock()
        self.previous = None
        self.next = 0
        self.cached = {}

    def snapshot(self):
        with self.lock:
            now = time.monotonic()
            if now < self.next:
                return self.cached
            result = dict(cpu_percent=None, memory=None, disk=None, load=None,
                          cores=os.cpu_count() or 1, uptime=None, sampled=time.time())
            try:
                values = [int(v) for v in (self.proc/'stat').read_text().splitlines()[0].split()[1:9]]
                current = (sum(values), values[3] + (values[4] if len(values)>4 else 0))
                if self.previous and current[0] > self.previous[0]:
                    result['cpu_percent'] = round(max(0, min(100, 100*(1-(current[1]-self.previous[1])/(current[0]-self.previous[0])))), 1)
                self.previous = current
                memory = {line.split(':',1)[0]: int(line.split()[1])*1024
                          for line in (self.proc/'meminfo').read_text().splitlines() if ':' in line}
                total = memory['MemTotal']; available = memory.get('MemAvailable', memory.get('MemFree',0))
                result['memory'] = dict(total=total, used=total-available, percent=round(100*(total-available)/total,1))
                result['uptime'] = int(float((self.proc/'uptime').read_text().split()[0]))
            except (OSError, ValueError, KeyError, IndexError):
                pass
            try:
                result['load'] = [round(v,2) for v in os.getloadavg()]
            except (AttributeError, OSError):
                pass
            try:
                disk = shutil.disk_usage(self.disk)
                result['disk'] = dict(total=disk.total, used=disk.used, free=disk.free, percent=round(100*disk.used/disk.total,1))
            except OSError:
                pass
            self.cached, self.next = result, now+5
            return result
