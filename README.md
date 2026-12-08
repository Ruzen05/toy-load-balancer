# toy-load-balancer

[![CI](https://github.com/Ruzen05/toy-load-balancer/actions/workflows/ci.yml/badge.svg)](https://github.com/Ruzen05/toy-load-balancer/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)

An L7 HTTP reverse-proxy load balancer built with FastAPI and `httpx`, supporting Round-Robin, Weighted Round-Robin, and Least-Connections routing, active background `/health` checks with hysteresis thresholds, passive failover retries, and a live control-plane dashboard (`/lb-dashboard`).

## Architecture

```mermaid
flowchart LR
    Client["Client HTTP Request"] --> LB["Toy Load Balancer Proxy"]
    LB --> Strategy{"Round-Robin / Weighted / Least-Conn"}
    Strategy --> B1["Backend 1 (:9001)"]
    Strategy --> B2["Backend 2 (:9002)"]
    Strategy --> B3["Backend 3 (:9003)"]
    HC["Background Health Checker (/health)"] -. Marks Unhealthy / Restores .-> LB
```

## Quickstart

```bash
uv sync --dev

# Run offline 3-backend round-robin & automatic failover demo
uv run toy-lb demo

# Start the reverse proxy balancing across upstream URLs
uv run toy-lb serve --port 8090 --backend http://127.0.0.1:9001 --backend http://127.0.0.1:9002
```

Then visit `http://127.0.0.1:8090/lb-dashboard` for live backend health and traffic telemetry.

## Running Tests

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest -v
```
