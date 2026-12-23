# CloudForge architecture

```mermaid
flowchart LR
  Browser --> API[Loopback HTTP API]
  API --> Controller[Desired-state controller]
  Controller --> DB[(SQLite)]
  Controller --> Runtime[Process or Docker runtime]
  Runtime --> A[Replica A]
  Runtime --> B[Replica B]
  API --> Router[Independent route snapshot]
  Router --> A
  Router --> B
  Router --> Metrics[Observed latency / outcomes]
  Metrics --> Controller
```

The control plane validates desired state and persists services, version history, autoscaler settings, lifecycle events and load reports. A serialized reconciliation loop replaces unhealthy replicas. Route selection has a separate condition lock: while the controller launches new replicas, traffic can continue on the current immutable route snapshot. Replacement only swaps routes after all new replicas pass readiness checks; old replicas are drained until in-flight requests finish or the bounded timeout expires. A failed launch leaves the last working route active.

Both runtime adapters start the bundled HTTP service using ephemeral loopback ports. Process workers watch their parent pipe to exit when the controller terminates. Docker workers run in separately tagged, non-root containers with read-only filesystems, dropped capabilities, CPU, memory and PID limits. A state-specific lease and ownership label scope cleanup to this controller; startup reconciles saved desired replicas. Every response carries its replica identity and version label.

Autoscaling is an opt-in request-rate policy over a five-second window. It estimates requests per replica and adds or removes one replica per decision, with a 15-second cooldown and downscale hysteresis. Limits: 1–6 configured replicas/service; 12 running desired replicas across the local cluster.

The benchmark exercises actual HTTP requests through the router, not generated metrics. Host CPU, memory and storage are OS-wide measurements, not per-replica/container consumption. Latency reports do not include a remote WAN or production workloads.

## Security and scope
Loopback-only server, exact Host validation, same-origin JSON mutation requests, bounded body sizes, workload names and replica counts. No arbitrary execution, credentials, paid services, public deployment or cloud API keys. It is a local research tool, not production-ready multi-tenant infrastructure. Docker mode uses local tagged images and loopback-published container ports. A public gateway, authenticated multi-tenant isolation and real multi-node scheduling remain deliberate future work.

## Trade-offs
- SQLite provides durable, simple local desired state; it is not a distributed consensus store.
- The process adapter validates orchestration independently of Docker; it does not sandbox workloads. Docker adds bounded container execution for the trusted bundled worker, not an untrusted tenant platform.
- Round-robin routing is deterministic and easy to inspect, but does not adapt to heterogeneous replica capacity.
- The bounded drain reduces disruption; it cannot guarantee zero downtime for every failure.
