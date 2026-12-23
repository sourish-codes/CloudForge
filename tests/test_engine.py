import tempfile, unittest, time
from pathlib import Path
from cloudforge.engine import Engine
class TestEngine(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.engine=Engine(Path(self.tmp.name)/"state.db",autostart=False)
    def tearDown(self):
        self.engine.close();self.tmp.cleanup()
    def test_real_replicas_and_round_robin(self):
        self.engine.deploy("web","v1",2)
        ids=[self.engine.request("web")["replica"] for _ in range(4)]
        self.assertNotEqual(ids[0],ids[1]);self.assertEqual(ids[:2],ids[2:])
        self.assertEqual(self.engine.state()["metrics"]["requests"],4)
    def test_fail_and_recover(self):
        self.engine.deploy("web","v1",2)
        dead=self.engine.fail("web")
        self.assertNotEqual(self.engine.request("web")["replica"],dead)
        self.engine.reconcile()
        s=self.engine.state()["services"][0]
        self.assertEqual(s["ready"],2);self.assertNotIn(dead,[r["id"] for r in s["instances"]])
    def test_scale_rollout_rollback(self):
        self.engine.deploy("web","v1",1)
        self.engine.scale("web",3);self.assertEqual(self.engine.state()["services"][0]["ready"],3)
        self.engine.rollout("web","v2");self.assertEqual(self.engine.request("web")["version"],"v2")
        self.engine.rollback("web");self.assertEqual(self.engine.request("web")["version"],"v1")
        self.engine.scale("web",1);self.assertEqual(self.engine.state()["services"][0]["ready"],1)
    def test_validation(self):
        for name,version,count in [("Bad","v1",1),("web",";bad",1),("web","v1",99),("web","v1",True)]:
            with self.assertRaises(ValueError):self.engine.deploy(name,version,count)
        self.assertEqual(self.engine.state()["services"],[])
if __name__=="__main__":unittest.main()
