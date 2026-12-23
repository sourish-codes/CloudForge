# Loopback HTTP API

Base URL: http://127.0.0.1:8003

GET /api/health: status and runtime.
GET /api/state: services, replica readiness, events, recent latency, host resources and load reports.

All POST requests require JSON and a matching local Origin when supplied.

| Path | JSON fields | Purpose |
|---|---|---|
| /api/deploy | name, version, replicas | Start a service |
| /api/scale | name, replicas | Update desired capacity |
| /api/rollout | name, version | Health-check and replace |
| /api/rollback | name | Restore previous version |
| /api/pause | name | Stop replicas, preserve desired state |
| /api/resume | name | Restore desired capacity |
| /api/fail | name | Test managed replica failure |
| /api/request | name | Send real HTTP request |
| /api/load | name, count, concurrency | Bounded load test |
| /api/policy | name, enabled, minimum, maximum, target | Autoscaling policy |

An invalid request returns HTTP 400, an unavailable workload returns 503, disallowed Origin or Host returns 403. Non-JSON mutations return 415. Load test count is bounded to 10–250 requests with 1–8 concurrent clients. Replica identity is returned for reproducibility.
