import concurrent.futures, tempfile, time, unittest
from pathlib import Path
from cloudforge.engine import Engine, ProcessRuntime
from cloudforge.policy import recommendation, validate_policy

class AdvancedTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"state.db"
        self.engine=Engine(self.path,autostart=False)
    def tearDown(self):
        self.engine.close();self.tmp.cleanup()
    def test_autoscale_policy_and_cooldown(self):
        e=self.engine
        e.deploy("web","v1",1)
        e.set_policy("web",True,1,3,1)
        for _ in range(12):e.request("web")
        now=time.time();e.autoscale(now)
        self.assertEqual(e.state()["services"][0]["replicas"],2)
        e.autoscale(now)
        self.assertEqual(e.state()["services"][0]["replicas"],2)
        e.autoscale(now+16)
        self.assertEqual(e.state()["services"][0]["replicas"],1)
    def test_pause_resume_and_persistence(self):
        e=self.engine;e.deploy("web","v1",2);e.pause("web")
        e.reconcile()
        self.assertEqual(e.state()["services"][0]["ready"],0)
        with self.assertRaises(RuntimeError):e.request("web")
        e.close();self.engine=Engine(self.path,autostart=False)
        self.engine.reconcile()
        self.assertTrue(self.engine.state()["services"][0]["paused"])
        self.engine.resume("web")
        self.assertEqual(self.engine.state()["services"][0]["ready"],2)
    def test_concurrent_load_report_persistence(self):
        e=self.engine;e.deploy("web","v1",2)
        report=e.load_test("web",40,4)
        self.assertEqual(report["success"],40)
        self.assertEqual(sorted(report["distribution"].values()),[20,20])
        self.assertGreater(report["throughput_rps"],0)
        e.close();self.engine=Engine(self.path,autostart=False)
        self.assertEqual(self.engine.state()["reports"][0]["success"],40)
    def test_route_replacement_under_traffic(self):
        e=self.engine;e.deploy("web","v1",2)
        def traffic():
            out=[]
            for _ in range(60):
                out.append(e.request("web")["version"]);time.sleep(.02)
            return out
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f=pool.submit(traffic)
            e.rollout("web","v2")
            result=f.result(timeout=15)
        self.assertEqual(len(result),60);self.assertEqual(e.request("web")["version"],"v2")
        self.assertTrue(set(result)<= {"v1","v2"})
    def test_failed_rollout_keeps_old_route(self):
        e=self.engine;e.deploy("web","v1",1)
        class FailingRuntime(ProcessRuntime):
            def start(self,name,version):
                if version=="bad":raise RuntimeError("Expected test failure")
                return super().start(name,version)
        e.runtime=FailingRuntime()
        with self.assertRaises(RuntimeError):e.rollout("web","bad")
        self.assertEqual(e.request("web")["version"],"v1")
        self.assertEqual(e.state()["services"][0]["version"],"v1")
    def test_policy_validation_and_limits(self):
        self.assertEqual(recommendation(115,2,1,3,10),3)
        self.assertEqual(recommendation(115,3,1,3,10),3)
        self.assertEqual(recommendation(17,2,1,3,10),2)
        self.assertEqual(recommendation(0,2,1,3,10),1)
        for values in [(True,0,2,5),(True,4,3,5),(True,1,7,5),(True,1,3,0),("yes",1,3,10)]:
            with self.assertRaises(ValueError):validate_policy(*values)
