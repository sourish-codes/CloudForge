# Docker edition

The process edition remains the default. Docker is an optional runtime adapter verified against Docker Desktop using Linux containers.

1. Install Docker Desktop, start the local engine, run `docker version`.
2. From this project root build two separate tagged demo images:
```powershell
docker build -f Dockerfile.worker --build-arg RELEASE=v1 -t cloudforge-worker:v1 .
docker build -f Dockerfile.worker --build-arg RELEASE=v2 -t cloudforge-worker:v2 .
```
3. Start the Docker edition separately:
```powershell
python -m cloudforge.server --runtime docker --port 8004
```
4. Open http://127.0.0.1:8004. Deploy a service using version v1, then roll out v2. The setting and observed replica objects distinguish the Docker runtime from processes.

The Docker state file is separate from process mode. The adapter uses local images with matching release labels only, a non-root worker, read-only root filesystem, dropped capabilities, no privilege escalation, bounded resources and loopback-published ports. It tracks only containers owned by the state-specific controller, never prunes global Docker resources, and holds a state lease to prevent competing controllers.

Image builds download the official Python base image from Docker Hub if not cached. No cloud provider or paid API is required. The application is for local development only, not a production security boundary for untrusted tenant code.

Integration tests require the Docker engine and both locally built image tags. Unit tests that do not require Docker remain runnable independently.

## Verification
Run the full suite with the actual Docker lifecycle test enabled:

```powershell
$env:CLOUDFORGE_DOCKER_TEST='1'
python -m unittest discover -s tests -v
```

On Windows, a per-user Docker Desktop installation is supported. If the Docker shell command is not found immediately after installing, reopen PowerShell so PATH is refreshed.

The verified Windows run passed all 17 tests, including the real two-container lifecycle integration. See [measured Docker report](../benchmarks/docker-report.json) for a separate 100-request live benchmark.
