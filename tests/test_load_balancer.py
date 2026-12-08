"""Tests for round-robin, weighted, least-connections, health failover, proxy, and CLI."""

from __future__ import annotations

import httpx
import pytest
from typer.testing import CliRunner

from toy_load_balancer.cli import app as cli_app
from toy_load_balancer.config import BalancerConfig
from toy_load_balancer.models import BackendNode
from toy_load_balancer.services.balancer import BackendPool
from toy_load_balancer.services.health import check_pool_once
from toy_load_balancer.services.sample_backends import create_sample_backend
from toy_load_balancer.web import create_load_balancer_app


def test_pool_routing_strategies() -> None:
    pool = BackendPool(
        [
            BackendNode(url="http://b1", weight=1, active_connections=3),
            BackendNode(url="http://b2", weight=2, active_connections=1),
            BackendNode(url="http://b3", weight=1, active_connections=0, healthy=False),
        ],
        strategy="round_robin",
    )
    picks = [pool.select_backend().url for _ in range(4)]  # type: ignore[union-attr]
    assert picks == ["http://b1", "http://b2", "http://b1", "http://b2"]

    pool.strategy = "weighted_round_robin"
    wpicks = [pool.select_backend().url for _ in range(6)]  # type: ignore[union-attr]
    assert wpicks.count("http://b2") == 4
    assert wpicks.count("http://b1") == 2

    pool.strategy = "least_connections"
    assert pool.select_backend().url == "http://b2"  # type: ignore[union-attr]


@pytest.mark.asyncio
async def test_proxy_failover_active_health_checks_and_recovery() -> None:
    apps = {
        "http://srv1": create_sample_backend("srv1"),
        "http://srv2": create_sample_backend("srv2"),
        "http://srv3": create_sample_backend("srv3"),
    }

    async def route_to_asgi(req: httpx.Request) -> httpx.Response:
        base = f"{req.url.scheme}://{req.url.host}"
        transport = httpx.ASGITransport(app=apps[base])
        async with httpx.AsyncClient(transport=transport, base_url=base) as c:
            return await c.request(
                req.method,
                req.url.raw_path.decode("ascii"),
                headers=req.headers,
                content=req.content,
            )

    async with httpx.AsyncClient(transport=httpx.MockTransport(route_to_asgi)) as client:
        cfg = BalancerConfig(
            backends=list(apps.keys()),
            unhealthy_threshold=2,
            healthy_threshold=1,
        )
        pool = BackendPool(cfg.backends, strategy="round_robin")
        lb = create_load_balancer_app(config=cfg, pool=pool, upstream_client=client)

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=lb),
            base_url="http://lb.test",
        ) as proxy_client:
            # 1. Round-robin across all 3
            seen = [(await proxy_client.get("/hello")).json()["backend"] for _ in range(6)]
            assert seen == ["srv1", "srv2", "srv3", "srv1", "srv2", "srv3"]

            # 2. Mark srv2 unhealthy across threshold=2 probes
            apps["http://srv2"].state.healthy = False
            await check_pool_once(pool, client, cfg)
            assert pool.nodes[1].healthy is True  # threshold=2 not yet hit
            await check_pool_once(pool, client, cfg)
            assert pool.nodes[1].healthy is False

            seen_after = [(await proxy_client.get("/hello")).json()["backend"] for _ in range(4)]
            assert "srv2" not in seen_after

            # 3. Recover srv2 cleanly
            apps["http://srv2"].state.healthy = True
            await check_pool_once(pool, client, cfg)
            assert pool.nodes[1].healthy is True

            # Control-plane routes
            assert (await proxy_client.get("/lb-dashboard")).status_code == 200
            stats = (await proxy_client.get("/lb-api/stats")).json()
            assert stats["healthy_backends"] == 3

            # All backends down -> 503
            for n in pool.nodes:
                n.healthy = False
            r503 = await proxy_client.get("/hello")
            assert r503.status_code == 503


def test_cli_demo() -> None:
    runner = CliRunner()
    res = runner.invoke(cli_app, ["demo"])
    assert res.exit_code == 0
    assert "Round-robin across 3 healthy nodes" in res.output
    assert "unhealthy failover" in res.output
