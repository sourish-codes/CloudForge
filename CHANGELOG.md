# Changelog

## v1.1.0 - Docker edition
- Added explicit Docker mode with isolated state, local release labels, restricted container permissions, loopback ports and owner-scoped cleanup.
- Added Docker adapter unit tests and an opt-in real Docker integration test. Verified real Docker lifecycle on Windows: 17/17 tests passed; two distinct worker images built and 100/100 live requests delivered.
- Added smoother cross-page motion, loading skeletons, responsive navigation spacing, and no duplicate sidebar credit.
- Added measured Docker benchmark report and updated setup documentation.

## v1.0.0-local
- Persistent local deployment engine, route draining and failed-rollout protection
- Request-driven autoscaling with configurable cooldown policy
- Load reports and host resource metrics
- Responsive premium workspace, service lifecycle and activity views
- Automated unit/integration tests and CI configuration
- Measured benchmark and documentation

## v0.1.0
- Supervised process runtime, round-robin HTTP routing and reconciliation
- Initial CloudForge home and workspace
