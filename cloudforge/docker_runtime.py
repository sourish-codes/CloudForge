"""Optional local Docker runtime. No arbitrary images or remote Docker daemons."""
import collections, hashlib, json, os, re, shutil, subprocess, time, uuid
from pathlib import Path
from urllib.request import urlopen

RELEASE=re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
CONTAINER_ID=re.compile(r"^[0-9a-f]{12,64}$")

class DockerCLI:
    def __init__(self):
        self.executable=shutil.which("docker")
        if not self.executable and os.name=="nt":
            candidates=[Path(os.environ.get("LOCALAPPDATA",""))/"Programs"/"DockerDesktop"/"resources"/"bin"/"docker.exe",
                        Path(os.environ.get("ProgramFiles","C:/Program Files"))/"Docker"/"Docker"/"resources"/"bin"/"docker.exe"]
            self.executable=next((str(p) for p in candidates if p.is_file()),None)
        if not self.executable:raise RuntimeError("Docker CLI not found. Install and start Docker Desktop first.")
        if os.environ.get("DOCKER_HOST"):raise RuntimeError("Unset DOCKER_HOST before running this local-only project.")
        context=self.run("context","show")
        details=json.loads(self.run("context","inspect",context))
        endpoint=details[0]["Endpoints"]["docker"]["Host"]
        if not (endpoint.startswith("npipe://") or endpoint.startswith("unix://")):
            raise RuntimeError("CloudForge requires a local Docker socket; remote contexts are not supported.")
        self.context=context
        self.run("version","--format","{{.Server.Version}}")
    def run(self,*args,timeout=35):
        cmd=[self.executable]
        if hasattr(self,"context"):cmd+=["--context",self.context]
        try:r=subprocess.run(cmd+list(args),capture_output=True,text=True,timeout=timeout,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        except subprocess.TimeoutExpired as e:raise RuntimeError("Docker command timed out") from e
        if r.returncode:raise RuntimeError((r.stderr.strip() or "Docker command failed")[:1000])
        return r.stdout.strip()

class StateLease:
    """Prevent two controllers using the same Docker-state path concurrently."""
    def __init__(self,path):
        path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
        self.file=open(path,"a+b");self.file.seek(0,2)
        if self.file.tell()==0:self.file.write(b"0");self.file.flush()
        self.file.seek(0)
        try:
            if os.name=="nt":
                import msvcrt
                msvcrt.locking(self.file.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as e:
            self.file.close();raise RuntimeError("Another CloudForge Docker controller owns this state.") from e
    def close(self):
        if not self.file.closed:self.file.close()

class DockerReplica:
    runtime="docker"
    def __init__(self,cli,cid,rid,version,port,owner):
        self.cli=cli;self.cid=cid;self.id=rid;self.version=version;self.port=port;self.owner=owner
    def output(self,path="/health"):
        with urlopen(f"http://127.0.0.1:{self.port}{path}",timeout=1) as response:result=json.load(response)
        if result.get("replica")!=self.id or result.get("version")!=self.version:raise RuntimeError("Container replica identity mismatch")
        return result
    def healthy(self):
        try:return self.output().get("status")=="ready"
        except (OSError,ValueError,RuntimeError):return False
    def stop(self):
        # Never stop an unrelated container or use a broad prune command.
        try:actual=self.cli.run("container","inspect","--format",'{{ index .Config.Labels "io.cloudforge.owner" }}',self.cid)
        except RuntimeError:return
        if actual!=self.owner:raise RuntimeError("Refusing to stop a container not owned by this controller")
        try:self.cli.run("container","stop","--time","2",self.cid,timeout=15)
        except RuntimeError:
            try:self.cli.run("container","rm","--force",self.cid,timeout=15)
            except RuntimeError:pass

class DockerRuntime:
    name="docker"
    def __init__(self,state,cli=None):
        self.cli=cli or DockerCLI()
        path=Path(state).resolve();self.owner=hashlib.sha256(str(path).encode()).hexdigest()[:16]
        self.lease=StateLease(str(path)+".lock")
        try:
            self.cleanup_stale()
        except Exception:self.lease.close();raise
    def cleanup_stale(self):
        ids=self.cli.run("container","ls","--all","--quiet","--filter",f"label=io.cloudforge.owner={self.owner}").splitlines()
        for cid in ids:
            if not CONTAINER_ID.fullmatch(cid):raise RuntimeError("Unexpected Docker container ID")
            r=DockerReplica(self.cli,cid,"stale","stale",0,self.owner);r.stop()
    def start(self,name,version):
        if not RELEASE.fullmatch(version):raise ValueError("Invalid release")
        image="cloudforge-worker:"+version
        try:label=self.cli.run("image","inspect","--format",'{{ index .Config.Labels "io.cloudforge.release" }}',image)
        except RuntimeError as e:raise RuntimeError(f"Build the local image first: {image}") from e
        if label!=version:raise RuntimeError("Local image release label does not match the desired version")
        rid=name+"-"+uuid.uuid4().hex[:10]
        cid=self.cli.run("run","--detach","--rm","--pull","never","--name","cf-"+self.owner[:6]+"-"+rid,
          "--label",f"io.cloudforge.owner={self.owner}","--label",f"io.cloudforge.service={name}",
          "--read-only","--cap-drop","ALL","--security-opt","no-new-privileges:true","--pids-limit","64","--memory","128m","--cpus","0.5",
          "--publish","127.0.0.1::8080",image,"--id",rid,"--version",version,timeout=60)
        if not CONTAINER_ID.fullmatch(cid):raise RuntimeError("Unexpected Docker container ID")
        replica=DockerReplica(self.cli,cid,rid,version,0,self.owner)
        try:
            output=self.cli.run("container","port",cid,"8080/tcp")
            line=next((s for s in output.splitlines() if s.startswith("127.0.0.1:")),None)
            if not line:raise RuntimeError("Expected loopback-only published port")
            replica.port=int(line.rsplit(":",1)[1])
            if not 1<=replica.port<=65535:raise RuntimeError("Invalid published port")
            deadline=time.monotonic()+15
            while time.monotonic()<deadline:
                if replica.healthy():return replica
                time.sleep(.2)
            raise RuntimeError("Docker replica did not pass readiness checks")
        except Exception:
            replica.stop();raise
    def close(self):
        self.lease.close()
