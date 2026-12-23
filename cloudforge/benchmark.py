"""Bounded concurrent load test against CloudForge-managed local workloads only."""
import collections, concurrent.futures, math, time

def run_load(engine,name,count=100,concurrency=4):
    if type(count) is not int or not 10<=count<=250: raise ValueError("Choose 10–250 requests")
    if type(concurrency) is not int or not 1<=concurrency<=8: raise ValueError("Choose 1–8 concurrent clients")
    with engine.lock:engine._row(name)
    def send(_):
        start=time.perf_counter()
        try:
            result=engine.request(name)
            return (True, result["replica"], (time.perf_counter()-start)*1000)
        except (RuntimeError,OSError):
            return (False,None,(time.perf_counter()-start)*1000)
    start=time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as ex:
        results=list(ex.map(send,range(count)))
    seconds=time.perf_counter()-start
    good=sorted(t for ok,_,t in results if ok)
    dist=collections.Counter(r for ok,r,_ in results if ok)
    return {"service":name,"requests":count,"concurrency":concurrency,"success":len(good),"failed":count-len(good),
            "seconds":round(seconds,3),"throughput_rps":round(len(good)/max(seconds,1e-6),2),
            "p50_ms":round(good[math.ceil(.5*len(good))-1],3) if good else None,
            "p95_ms":round(good[math.ceil(.95*len(good))-1],3) if good else None,
            "distribution":dict(dist)}
