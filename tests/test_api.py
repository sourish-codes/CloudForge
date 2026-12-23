import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from cloudforge.engine import free_port
class APITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.port=free_port()
        cls.url=f"http://127.0.0.1:{cls.port}"
        cls.process=subprocess.Popen([sys.executable,"-m","cloudforge.server","--port",str(cls.port),"--state",str(Path(cls.tmp.name)/"state.db")],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                with urlopen(cls.url+"/api/health",timeout=.3):return
            except OSError:time.sleep(.05)
        cls.process.terminate();cls.process.wait(timeout=5);cls.tmp.cleanup()
        raise RuntimeError("Test API failed to start")
    @classmethod
    def tearDownClass(cls):
        cls.process.terminate();cls.process.wait(timeout=5);cls.tmp.cleanup()
    def call(self,path,data=None,headers=None):
        req=Request(self.url+path,data=json.dumps(data).encode() if data is not None else None,headers={"Content-Type":"application/json",**(headers or {})})
        with urlopen(req,timeout=12) as r:return json.load(r)
    def test_http_lifecycle(self):
        self.assertTrue(self.call("/api/health")["ok"])
        self.assertTrue(self.call("/api/deploy",{"name":"api-test","version":"v1","replicas":2})["ok"])
        r=self.call("/api/load",{"name":"api-test","count":20,"concurrency":2})
        self.assertEqual(r["success"],20)
        self.assertEqual(sorted(r["distribution"].values()),[10,10])
        self.assertTrue(self.call("/api/pause",{"name":"api-test"})["ok"])
        self.assertTrue(self.call("/api/resume",{"name":"api-test"})["ok"])
        self.assertEqual(self.call("/api/state")["services"][0]["ready"],2)
        with self.assertRaises(HTTPError) as e:self.call("/api/deploy",{"name":"invalid name","version":"v1","replicas":1})
        self.assertEqual(e.exception.code,400);e.exception.close()
    def test_origin_rejected(self):
        with self.assertRaises(HTTPError) as e:self.call("/api/deploy",{"name":"blocked","version":"v1","replicas":1},{"Origin":"https://example.invalid"})
        self.assertEqual(e.exception.code,403);e.exception.close()
    def test_ui_served(self):
        for path,marker in [("/",b"Build. Deploy."),("/workspace",b"Infrastructure overview"),("/app.js",b"Measured load reports")]:
            with urlopen(self.url+path,timeout=3) as r:self.assertIn(marker,r.read())
