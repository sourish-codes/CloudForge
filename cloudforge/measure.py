"""Reproducible local process-runtime benchmark on an isolated temporary state DB."""
import argparse,json,platform,tempfile,time
from pathlib import Path
from cloudforge.engine import Engine

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,default=Path("benchmarks/local-report.json"))
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        e=Engine(Path(tmp)/"state.db",autostart=False)
        try:
            e.deploy("benchmark","v1",1)
            runs=[]
            for replicas in (1,3,3,1,1,3):
                e.scale("benchmark",replicas)
                e.load_test("benchmark",20,4)  # warm the current replica set
                runs.append({"replicas":replicas,**e.load_test("benchmark",120,8)})
            e.scale("benchmark",3)
            dead=e.fail("benchmark");t=time.perf_counter()
            fallback=e.request("benchmark")
            e.reconcile();recovery=(time.perf_counter()-t)*1000
            recovered=e.state()["services"][0]["ready"]
            e.set_policy("benchmark",True,3,4,1)
            with e.route_lock:e.samples.clear()  # isolate autoscaling trigger from earlier trials
            traffic=e.load_test("benchmark",40,4)
            e.autoscale()
            scale_count=e.state()["services"][0]["replicas"]
            e.set_policy("benchmark",False,1,6,10)
            report={"scope":"Local process runtime; bundled HTTP demo, not production or Docker.",
                    "platform":platform.system(),"python":platform.python_version(),
                    "method":"Six alternated runs; 20 warmup requests per run, 120 measured requests with 8 clients. Local machine only.",
                    "runs":runs,
                    "recovery":{"ready_after":recovered,"failed_replica":dead,"fallback_succeeded":fallback["replica"]!=dead,"reconcile_and_request_ms":round(recovery,2)},
                    "autoscale":{"starting_replicas":3,"ending_replicas":scale_count,"measured_requests":traffic["success"],"target_rps_per_replica":1}}
        finally:e.close()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2))
if __name__=="__main__":main()
