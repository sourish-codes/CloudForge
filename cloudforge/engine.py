"""Desired state, supervised replicas, health reconciliation and rolling replacement."""
import collections, json, re, socket, sqlite3, statistics, subprocess, sys, threading, time, uuid
from dataclasses import dataclass
from pathlib import Path
from cloudforge.hostmetrics import HostMetrics
from cloudforge.policy import recommendation, validate_policy, WINDOW_SECONDS, COOLDOWN_SECONDS
from urllib.request import urlopen

NAME=re.compile(r"^[a-z][a-z0-9-]{0,31}$")
VERSION=re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")

def validate(name, version, replicas):
    if not isinstance(name,str) or not NAME.fullmatch(name): raise ValueError("Use a lowercase service name (1–32 characters).")
    if not isinstance(version,str) or not VERSION.fullmatch(version): raise ValueError("Invalid version.")
    if type(replicas) is not int or not 1<=replicas<=6: raise ValueError("Choose 1–6 replicas.")

def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1",0));return s.getsockname()[1]

@dataclass
class Replica:
    id:str
    version:str
    port:int
    process:object
    runtime:str="process"
    def output(self,path="/health"):
        with urlopen(f"http://127.0.0.1:{self.port}{path}",timeout=1) as r:
            result=json.load(r)
        if result.get("replica")!=self.id or result.get("version")!=self.version: raise RuntimeError("Replica identity mismatch")
        return result
    def healthy(self):
        if self.process.poll() is not None: return False
        try: return self.output().get("status")=="ready"
        except (OSError,ValueError,RuntimeError): return False
    def stop(self):
        if self.process.poll() is None:
            self.process.terminate()
            try: self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill();self.process.wait(timeout=3)
        if self.process.stdin is not None:self.process.stdin.close()

class ProcessRuntime:
    name="process"
    def start(self,name,version):
        rid=name+"-"+uuid.uuid4().hex[:10];port=free_port()
        process=subprocess.Popen([sys.executable,"-m","cloudforge.worker","--port",str(port),"--id",rid,"--version",version,"--watch-parent"],
                                  stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                  creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        r=Replica(rid,version,port,process)
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            if r.healthy(): return r
            if process.poll() is not None: break
            time.sleep(.1)
        r.stop();raise RuntimeError("Replica did not become healthy")

class Engine:
    def __init__(self,path,runtime=None,autostart=True):
        path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(path,check_same_thread=False)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""CREATE TABLE IF NOT EXISTS services(name TEXT PRIMARY KEY, version TEXT NOT NULL, replicas INTEGER NOT NULL, previous TEXT);
          CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, at REAL NOT NULL, service TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL);""")
        self.db.execute("CREATE TABLE IF NOT EXISTS load_reports(id INTEGER PRIMARY KEY, at REAL NOT NULL, report TEXT NOT NULL)")
        self.db.commit()
        columns={r[1] for r in self.db.execute("PRAGMA table_info(services)")}
        for name,definition in [("paused","INTEGER NOT NULL DEFAULT 0"),("auto","INTEGER NOT NULL DEFAULT 0"),("minimum","INTEGER NOT NULL DEFAULT 1"),("maximum","INTEGER NOT NULL DEFAULT 6"),("target_rps","REAL NOT NULL DEFAULT 10")]:
            if name not in columns:self.db.execute(f"ALTER TABLE services ADD COLUMN {name} {definition}")
        self.db.commit()
        self.runtime=runtime or ProcessRuntime();self.host=HostMetrics(path.parent)
        self.lock=threading.RLock();self.live={};self.cursor=collections.defaultdict(int)
        self.samples=collections.deque(maxlen=10000);self.restarts=0;self.stop_event=threading.Event()
        self.route_lock=threading.Condition(threading.RLock());self.routes={};self.inflight=collections.Counter();self.cooldown={};self.reports=collections.deque((json.loads(r[0]) for r in self.db.execute("SELECT report FROM load_reports ORDER BY id DESC LIMIT 20")),maxlen=20)
        self.thread=threading.Thread(target=self._loop,daemon=True)
        if autostart: self.thread.start()
    def _event(self,name,action,detail):
        self.db.execute("INSERT INTO events(at,service,action,detail) VALUES(?,?,?,?)",(time.time(),name,action,detail));self.db.commit()
    def _row(self,name):
        r=self.db.execute("SELECT * FROM services WHERE name=?",(name,)).fetchone()
        if r is None: raise ValueError("Unknown service")
        return r
    def deploy(self,name,version,replicas):
        validate(name,version,replicas)
        with self.lock:
            if self.db.execute("SELECT 1 FROM services WHERE name=?",(name,)).fetchone(): raise ValueError("Service already exists")
            if self.db.execute("SELECT count(*) FROM services").fetchone()[0]>=8: raise ValueError("Limit: eight services")
            self._check_budget(replicas)
            started=self._launch(name,version,replicas)
            try:
                self.db.execute("INSERT INTO services(name,version,replicas,previous) VALUES(?,?,?,NULL)",(name,version,replicas));self.db.commit()
            except Exception:
                for r in started:r.stop()
                raise
            self.live[name]=started;self._publish(name);self._event(name,"deploy",f"Started {replicas} healthy replicas, version {version}")
    def _publish(self,name):
        with self.route_lock:self.routes[name]=tuple(self.live.get(name,[]))
    def _retire(self,rs):
        deadline=time.monotonic()+8
        with self.route_lock:
            while any(self.inflight[r.id] for r in rs) and time.monotonic()<deadline:
                self.route_lock.wait(timeout=.1)
        for r in rs:r.stop()
    def _check_budget(self,delta):
        desired=self.db.execute("SELECT coalesce(sum(replicas),0) FROM services WHERE paused=0").fetchone()[0]
        if desired+delta>12:raise ValueError("Cluster limit: twelve desired replicas")
    def _launch(self,name,version,count):
        out=[]
        try:
            for _ in range(count):out.append(self.runtime.start(name,version))
            return out
        except Exception:
            for r in out:r.stop()
            raise
    def scale(self,name,count):
        with self.lock:
            row=self._row(name);validate(name,row["version"],count)
            if row["paused"]:raise ValueError("Resume the service before scaling")
            self._check_budget(count-row["replicas"])
            old=self.live.get(name,[]);healthy=[r for r in old if r.healthy()]
            for r in old:
                if r not in healthy:r.stop()
            self.live[name]=healthy;self._publish(name)
            extra=self._launch(name,row["version"],max(0,count-len(healthy)))
            self.live[name].extend(extra)
            excess=self.live[name][count:];self.live[name]=self.live[name][:count]
            self.db.execute("UPDATE services SET replicas=? WHERE name=?",(count,name));self.db.commit()
            self._publish(name);self._retire(excess)
            self._event(name,"scale",f"Desired replicas: {count}")
    def rollout(self,name,version):
        with self.lock:
            row=self._row(name);validate(name,version,row["replicas"])
            if row["paused"]:raise ValueError("Resume the service before rollout")
            if version==row["version"]:raise ValueError("Choose a different version")
            fresh=self._launch(name,version,row["replicas"])
            old=self.live.get(name,[])
            self.db.execute("UPDATE services SET version=?, previous=? WHERE name=?",(version,row["version"],name));self.db.commit()
            self.live[name]=fresh
            self._publish(name);self._retire(old)
            self._event(name,"rollout",f"{row['version']} to {version}; replacement replicas passed health checks before switch")
    def rollback(self,name):
        with self.lock:
            row=self._row(name)
            if not row["previous"]:raise ValueError("No previous version")
            self.rollout(name,row["previous"])
            self._event(name,"rollback",f"Restored {row['previous']}")
    def pause(self,name):
        with self.lock:
            row=self._row(name)
            if row["paused"]:raise ValueError("Service already paused")
            old=self.live.get(name,[]);self.live[name]=[];self._publish(name)
            self.db.execute("UPDATE services SET paused=1 WHERE name=?",(name,));self.db.commit()
            self._retire(old);self._event(name,"pause","Removed routes and stopped managed replicas")
    def resume(self,name):
        with self.lock:
            row=self._row(name)
            if not row["paused"]:raise ValueError("Service is already running")
            self._check_budget(row["replicas"]);fresh=self._launch(name,row["version"],row["replicas"])
            self.db.execute("UPDATE services SET paused=0 WHERE name=?",(name,));self.db.commit()
            self.live[name]=fresh;self._publish(name);self.cooldown[name]=time.time()
            self._event(name,"resume","Restored desired capacity")
    def set_policy(self,name,enabled,minimum,maximum,target):
        validate_policy(enabled,minimum,maximum,target)
        with self.lock:
            self._row(name)
            self.db.execute("UPDATE services SET auto=?, minimum=?, maximum=?, target_rps=? WHERE name=?",(int(enabled),minimum,maximum,target,name));self.db.commit()
            self.cooldown[name]=time.time()-COOLDOWN_SECONDS
            self._event(name,"autoscale policy",f"{'Enabled' if enabled else 'Disabled'}; {minimum}-{maximum}; target {target} req/s/replica")
    def autoscale(self,now=None):
        now=time.time() if now is None else now
        with self.lock:
            with self.route_lock:recent=[x for x in self.samples if now-WINDOW_SECONDS<=x[0]<=now]
            for row in self.db.execute("SELECT * FROM services WHERE auto=1 AND paused=0").fetchall():
                n=row["name"]
                if now-self.cooldown.get(n,0)<COOLDOWN_SECONDS:continue
                rate=sum(x[3]==n for x in recent)/WINDOW_SECONDS
                desired=recommendation(rate,row["replicas"],row["minimum"],row["maximum"],row["target_rps"])
                if desired!=row["replicas"]:
                    try:
                        self.scale(n,desired)
                        self._event(n,"autoscale",f"Observed {rate:.1f} req/s; {row['replicas']} to {desired} replicas")
                    except (ValueError,RuntimeError) as e:self._event(n,"autoscale blocked",str(e))
                    self.cooldown[n]=now
    def fail(self,name):
        with self.lock:
            self._row(name);ready=[r for r in self.live.get(name,[]) if r.healthy()]
            if not ready:raise ValueError("No healthy replica to stop")
            target=ready[0];target.stop();self._event(name,"failure",f"Stopped managed replica {target.id}")
            return target.id
    def reconcile(self):
        with self.lock:
            for row in self.db.execute("SELECT * FROM services").fetchall():
                name=row["name"];old=self.live.get(name,[])
                if row["paused"]:
                    self.live[name]=[];self._publish(name);self._retire(old);continue
                good=[]
                for r in old:
                    if r.version==row["version"] and r.healthy():good.append(r)
                    else:r.stop();self._event(name,"unhealthy",r.id)
                self.live[name]=good;self._publish(name)
                missing=row["replicas"]-len(good)
                if missing>0:
                    try:
                        self.live[name].extend(self._launch(name,row["version"],missing));self._publish(name)
                        self.restarts+=missing if old else 0
                        self._event(name,"recovery",f"Reconciled {missing} missing replicas")
                    except Exception as e:self._event(name,"error",str(e))
    def _loop(self):
        while not self.stop_event.is_set():
            try:self.reconcile();self.autoscale()
            except Exception:pass
            self.stop_event.wait(1)
    def request(self,name):
        if not isinstance(name,str) or not NAME.fullmatch(name):raise ValueError("Invalid service")
        start=time.perf_counter()
        with self.route_lock:
            if name not in self.routes:raise ValueError("Unknown service")
            rs=list(self.routes[name])
            if not rs:
                self.samples.append((time.time(),0,False,name));raise RuntimeError("No replicas available")
            offset=self.cursor[name]%len(rs);self.cursor[name]+=1
            for r in rs:self.inflight[r.id]+=1
        ok=False
        try:
            for r in rs[offset:]+rs[:offset]:
                try:
                    output=r.output("/")
                    ok=True
                    return {**output,"latency_ms":round((time.perf_counter()-start)*1000,3)}
                except (OSError,ValueError,RuntimeError):continue
            raise RuntimeError("All replicas failed")
        finally:
            with self.route_lock:
                self.samples.append((time.time(),round((time.perf_counter()-start)*1000,3),ok,name))
                for r in rs:
                    self.inflight[r.id]-=1
                    if not self.inflight[r.id]:del self.inflight[r.id]
                self.route_lock.notify_all()
    def load_test(self,name,count,concurrency):
        from cloudforge.benchmark import run_load
        report=run_load(self,name,count,concurrency)
        report["measured_at"]=time.time()
        with self.lock:
            self.reports.appendleft(report);self.db.execute("INSERT INTO load_reports(at,report) VALUES(?,?)",(report["measured_at"],json.dumps(report)));self.db.commit();self._event(name,"load test",f"{report['success']}/{count} succeeded, p95 {report['p95_ms']} ms")
        return report
    def state(self):
        with self.lock:
            services=[]
            for row in self.db.execute("SELECT * FROM services ORDER BY name").fetchall():
                rs=self.live.get(row["name"],[])
                replicas=[{"id":r.id,"version":r.version,"healthy":r.healthy(),"runtime":r.runtime} for r in rs]
                services.append({**dict(row),"instances":replicas,"ready":sum(r["healthy"] for r in replicas)})
            with self.route_lock:recent=[s for s in self.samples if time.time()-s[0]<=60]
            lat=sorted(s[1] for s in recent if s[2]);p95=lat[min(len(lat)-1,max(0,int(.95*len(lat)+.999)-1))] if lat else None
            return {"runtime":self.runtime.name,"host":self.host.sample(),"services":services,"reports":list(self.reports),"events":[dict(r) for r in self.db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 70")],
                    "metrics":{"requests":len(recent),"success":sum(s[2] for s in recent),"p95_ms":p95,"restarts":self.restarts,"latencies":[s[1] for s in recent if s[2]][-70:]}}
    def close(self):
        self.stop_event.set()
        if self.thread.is_alive():self.thread.join(timeout=20)
        with self.lock:
            for rs in self.live.values():
                for r in rs:r.stop()
            self.db.close()
            if hasattr(self.runtime,"close"):self.runtime.close()
