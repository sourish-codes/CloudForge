import os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from cloudforge.docker_runtime import DockerRuntime, DockerReplica
from cloudforge.engine import Engine

class FakeCLI:
    def __init__(self,owner=None,port="127.0.0.1:49123",image_label="v1"):
        self.commands=[];self.owner=owner;self.port=port;self.image_label=image_label
    def run(self,*args,**kwargs):
        self.commands.append(args)
        if args[:2]==("container","ls"):return ""
        if args[:2]==("image","inspect"):return self.image_label
        if args[0]=="run":return "a"*64
        if args[:2]==("container","port"):return self.port
        if args[:2]==("container","inspect"):return self.owner
        return ""

class DockerAdapterUnit(unittest.TestCase):
    def test_safe_local_container_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            cli=FakeCLI()
            r= DockerRuntime(Path(tmp)/"state.db",cli)
            cli.owner=r.owner
            try:
                with patch.object(DockerReplica,"healthy",return_value=True):
                    replica=r.start("web","v1")
                self.assertEqual(replica.port,49123)
                cmd=next(c for c in cli.commands if c[0]=="run")
                for flag in ["--rm","--read-only","--cap-drop","--security-opt","--memory","--cpus","--pids-limit","--publish","--pull"]:
                    self.assertIn(flag,cmd)
                self.assertIn("127.0.0.1::8080",cmd)
                self.assertIn("cloudforge-worker:v1",cmd)
                self.assertEqual(cmd[cmd.index("--pull")+1],"never")
                replica.stop()
                self.assertTrue(any(c[:2]==("container","stop") for c in cli.commands))
            finally:r.close()
    def test_wrong_release_never_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            cli=FakeCLI(image_label="v2");r=DockerRuntime(Path(tmp)/"state.db",cli)
            try:
                with self.assertRaises(RuntimeError):r.start("web","v1")
                self.assertFalse(any(c[0]=="run" for c in cli.commands))
            finally:r.close()
    def test_unexpected_port_cleanup_and_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            cli=FakeCLI(port="0.0.0.0:12345");r=DockerRuntime(Path(tmp)/"state.db",cli);cli.owner=r.owner
            try:
                with self.assertRaises(RuntimeError):r.start("web","v1")
                self.assertTrue(any(c[:2]==("container","stop") for c in cli.commands))
            finally:r.close()
        cli=FakeCLI(owner="different")
        replica=DockerReplica(cli,"a"*64,"web","v1",49123,"expected")
        with self.assertRaises(RuntimeError):replica.stop()
        self.assertFalse(any(c[:2]==("container","stop") for c in cli.commands))

@unittest.skipUnless(os.environ.get("CLOUDFORGE_DOCKER_TEST")=="1","Opt-in: requires local Docker and built v1/v2 images")
class DockerIntegration(unittest.TestCase):
    def test_real_containers_and_rollout(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"docker.db";runtime=DockerRuntime(path);e=Engine(path,runtime=runtime,autostart=False)
            try:
                e.deploy("docker-test","v1",2)
                self.assertEqual(e.state()["services"][0]["ready"],2)
                report=e.load_test("docker-test",20,2)
                self.assertEqual(report["success"],20)
                self.assertEqual(sorted(report["distribution"].values()),[10,10])
                for replica in e.state()["services"][0]["instances"]:self.assertEqual(replica["runtime"],"docker")
                e.rollout("docker-test","v2")
                self.assertEqual(e.request("docker-test")["version"],"v2")
                e.rollback("docker-test");self.assertEqual(e.request("docker-test")["version"],"v1")
                dead=e.fail("docker-test");e.reconcile()
                self.assertEqual(e.state()["services"][0]["ready"],2)
                self.assertNotIn(dead,[x["id"] for x in e.state()["services"][0]["instances"]])
            finally:e.close()
