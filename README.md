# CloudForge

[![CI](https://github.com/sourish-codes/CloudForge/actions/workflows/ci.yml/badge.svg)](https://github.com/sourish-codes/CloudForge/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Docker](https://img.shields.io/badge/Docker-Supported-2496ED?logo=docker&logoColor=white)](docs/docker.md)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
![Version](https://img.shields.io/badge/Version-1.1-blue)
![Architecture](https://img.shields.io/badge/Architecture-Local--First-purple)

**CloudForge** is an educational, local-first cloud infrastructure control plane by Sourish Saha. It implements real supervised HTTP replicas, not simulated infrastructure metrics.

## Run locally
Requires Python 3.11+ and no external Python packages.

```powershell
python -m cloudforge.server
```
Open http://127.0.0.1:8003. Use Ctrl+C when started in a terminal. Desired state is saved to .cloudforge/state.db, excluded from Git.

## Run with Docker

Install Docker Desktop with the WSL 2 backend on Windows (or use a local Linux Docker engine). From the project root:

```powershell
docker build -f Dockerfile.worker --build-arg RELEASE=v1 -t cloudforge-worker:v1 .
docker build -f Dockerfile.worker --build-arg RELEASE=v2 -t cloudforge-worker:v2 .
python -m cloudforge.server --runtime docker --port 8004
```

Open http://127.0.0.1:8004/workspace. Docker mode persists its desired state separately in `.cloudforge/docker-state.db`. See [Docker setup](docs/docker.md).

## Features
- Create, scale, pause and resume deployments.
- Round-robin routing with measured response latency, live health checks and automatic reconciliation.
- Health-checked replacement, request draining, failed-rollout protection and rollback.
- Opt-in request-rate autoscaling, bounded limits, cooldown and hysteresis.
- Bounded concurrent load tests, persisted throughput, p50/p95 latency, success rates and per-replica distribution.
- Host CPU/memory/storage readings and persistent control-plane event history.
- Premium, responsive workspace with gradient visual design, animated navigation, accessible loading states and reduced-motion support.
- Optional real Docker container runtime: local tagged images, bounded resources, non-root workers and loopback-only ports.
- Loopback-only API, input bounds and origin validation.

## Try it
1. Open Workspace, create storefront with two replicas.
2. In Services, Send requests; observe alternating replica IDs.
3. Stop replica; inspect the recovery event and new replica.
4. Roll out v2, then roll back to v1.
5. Run Load test (100 requests, 4 concurrent clients) and inspect Observability.
6. Enable Autoscale with target 1 req/s, run a batch, and inspect changes after a reconciliation interval. Disable it when finished.

## Evaluation
```powershell
python -m unittest discover -s tests -v
node --check web/app.js
python -m cloudforge.measure --output benchmarks/local-report.json
```
The process benchmark uses separate temporary state, not your live workspace. Values depend on the machine. [Architecture](docs/architecture.md) | [API](docs/api.md) | [Measured report](benchmarks/local-report.json)

### Verified Docker run (23 December 2026)

| Metric | Observed value |
| --- | ---: |
| Automated tests (Docker enabled) | 17/17 passed |
| Requests delivered | 100/100 |
| Concurrent clients | 4 |
| Ready replicas | 2/2 |
| Request distribution | 50, 50 |
| Throughput | 626.7 req/s |
| Median latency | 3.99 ms |
| P95 latency | 13.56 ms |

Measured on a Windows laptop using Docker Desktop's Linux engine 29.10.2; this is one bounded local demo benchmark, not a production capacity claim. See [Docker report](benchmarks/docker-report.json). Integration tests exercise real container deployment, balanced routing, version rollout, rollback and recovery. GitHub Actions CI has successfully completed its initial remote workflow run on 24 December 2026.

## Scope and roadmap
CloudForge supports two real local runtimes for a bundled HTTP demonstration workload: supervised Python processes and restricted Docker containers. Process mode uses version labels; Docker mode uses separately tagged local images. Multi-node scheduling, Kubernetes integration, public cloud provisioning and production multi-tenant security are outside this edition. No paid cloud accounts are required or configured. Do not expose this unauthenticated development server publicly.

## License

CloudForge is released under the [MIT License](LICENSE).

Copyright (c) 2026 Sourish.

| GitHub: [sourish-codes](https://github.com/sourish-codes).

--- 
