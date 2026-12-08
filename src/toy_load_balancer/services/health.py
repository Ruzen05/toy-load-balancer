"""Active `/health` HTTP probes with hysteresis thresholds and background task runner."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import httpx

from toy_load_balancer.config import BalancerConfig
from toy_load_balancer.models import BackendNode
from toy_load_balancer.services.balancer import BackendPool


async def probe_backend(
    node: BackendNode,
    client: httpx.AsyncClient,
    config: BalancerConfig,
) -> bool:
    """Execute one health check HTTP GET against `node.url + config.health_path`."""
    target = f"{node.url}{config.health_path}"
    now = datetime.now(UTC)
    node.last_checked = now
    try:
        resp = await client.get(target, timeout=config.health_timeout)
        ok = 200 <= resp.status_code < 400
        err_msg = None if ok else f"HTTP {resp.status_code}"
    except httpx.HTTPError as exc:
        ok = False
        err_msg = str(exc)

    if ok:
        node.consecutive_failures = 0
        node.consecutive_successes += 1
        node.last_error = None
        if not node.healthy and node.consecutive_successes >= config.healthy_threshold:
            node.healthy = True
    else:
        node.consecutive_successes = 0
        node.consecutive_failures += 1
        node.last_error = err_msg
        if node.healthy and node.consecutive_failures >= config.unhealthy_threshold:
            node.healthy = False
    return node.healthy


async def check_pool_once(
    pool: BackendPool,
    client: httpx.AsyncClient,
    config: BalancerConfig,
) -> dict[str, bool]:
    """Run health probes concurrently across all backends in `pool`."""
    results = await asyncio.gather(*(probe_backend(node, client, config) for node in pool.nodes))
    return {node.url: healthy for node, healthy in zip(pool.nodes, results, strict=True)}
