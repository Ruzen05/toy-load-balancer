# Changelog

## 0.1.0 - 2026-12-08

- Initial release of `toy-load-balancer`.
- Implemented Round-Robin, Weighted Round-Robin, and Least-Connections routing algorithms.
- Implemented active periodic `/health` probing with hysteresis thresholds and automatic failover recovery.
- Added FastAPI L7 reverse-proxy control plane UI, toy backend pool generator, and Rich CLI (`toy-lb`).
