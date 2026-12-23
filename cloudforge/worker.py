"""Built-in HTTP demo workload; never executes user-provided commands."""
import argparse, json, os, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--id", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--watch-parent", action="store_true")
    args=p.parse_args()
    class Workload(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in ("/", "/health"):
                self.send_error(404); return
            payload=json.dumps({"replica":args.id,"version":args.version,"status":"ready","pid":os.getpid()}).encode()
            self.send_response(200);self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(payload)));self.end_headers();self.wfile.write(payload)
        def log_message(self,*args): pass
    if args.watch_parent:
        def watch():
            sys.stdin.buffer.read(1)
            os._exit(0)
        threading.Thread(target=watch,daemon=True).start()
    ThreadingHTTPServer((args.host,args.port),Workload).serve_forever()

if __name__=="__main__": main()
