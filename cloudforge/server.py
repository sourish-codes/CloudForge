"""Loopback-only API and browser UI."""
import argparse,json,mimetypes,os
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from cloudforge.engine import Engine

ROOT=Path(__file__).resolve().parent.parent
def run(port=None,state=None,runtime_name="process"):
    port=port if port is not None else (8004 if runtime_name=="docker" else 8003)
    state=state or ROOT/".cloudforge"/("docker-state.db" if runtime_name=="docker" else "state.db")
    runtime=None
    if runtime_name=="docker":
        from cloudforge.docker_runtime import DockerRuntime
        runtime=DockerRuntime(state)
    try:engine=Engine(state,runtime=runtime)
    except Exception:
        if runtime:runtime.close()
        raise
    class Handler(BaseHTTPRequestHandler):
        def _host_ok(self):
            host=self.headers.get("Host","")
            return host in (f"localhost:{self.server.server_port}",f"127.0.0.1:{self.server.server_port}")
        def _json(self,obj,status=200):
            body=json.dumps(obj).encode();self.send_response(status);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store");self.end_headers();self.wfile.write(body)
        def do_GET(self):
            if not self._host_ok():self._json({"error":"Invalid host"},403);return
            path=urlsplit(self.path).path
            if path=="/api/state":self._json(engine.state());return
            if path=="/api/health":self._json({"ok":True,"runtime":engine.runtime.name});return
            pages={"/":"index.html","/workspace":"workspace.html","/app.js":"app.js","/style.css":"style.css"}
            if path not in pages:self.send_error(404);return
            f=ROOT/"web"/pages[path];body=f.read_bytes(); self.send_response(200)
            self.send_header("Content-Type",mimetypes.guess_type(f)[0] or "application/octet-stream")
            self.send_header("Content-Length",str(len(body)));self.send_header("X-Content-Type-Options","nosniff");self.end_headers();self.wfile.write(body)
        def do_POST(self):
            if not self._host_ok() or self.headers.get("Origin") not in (None,f"http://{self.headers.get('Host')}"):
                self._json({"error":"Invalid origin"},403);return
            if self.headers.get_content_type()!="application/json":self._json({"error":"JSON required"},415);return
            try:
                length=int(self.headers.get("Content-Length","0"))
                if not 0<length<=4096:raise ValueError("Invalid body length")
                data=json.loads(self.rfile.read(length))
                if not isinstance(data,dict):raise ValueError("Expected object")
                p=urlsplit(self.path).path;name=data.get("name")
                if p=="/api/deploy":engine.deploy(name,data.get("version"),data.get("replicas"))
                elif p=="/api/scale":engine.scale(name,data.get("replicas"))
                elif p=="/api/rollout":engine.rollout(name,data.get("version"))
                elif p=="/api/rollback":engine.rollback(name)
                elif p=="/api/fail":self._json({"stopped":engine.fail(name)});return
                elif p=="/api/pause":engine.pause(name)
                elif p=="/api/resume":engine.resume(name)
                elif p=="/api/policy":engine.set_policy(name,data.get("enabled"),data.get("minimum"),data.get("maximum"),data.get("target"))
                elif p=="/api/load":self._json(engine.load_test(name,data.get("count"),data.get("concurrency")));return
                elif p=="/api/request":self._json(engine.request(name));return
                else:self._json({"error":"Unknown endpoint"},404);return
                self._json({"ok":True})
            except (ValueError,TypeError,OverflowError) as e:self._json({"error":str(e)},400)
            except (RuntimeError,OSError) as e:self._json({"error":str(e)},503)
        def log_message(self,*args):pass
    try:
        server=ThreadingHTTPServer(("127.0.0.1",port),Handler)
        print(f"CloudForge: http://127.0.0.1:{server.server_port} ({engine.runtime.name} runtime)",flush=True)
        server.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        if 'server' in locals():server.server_close()
        engine.close()

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--port",type=int);p.add_argument("--state",type=Path);p.add_argument("--runtime",choices=["process","docker"],default="process")
    args=p.parse_args();run(args.port,args.state,args.runtime)
