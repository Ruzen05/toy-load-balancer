"""FastAPI L7 reverse-proxy load balancer + control-plane dashboard."""

from __future__ import annotations

import asyncio
import contextlib
import html

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from toy_load_balancer.config import BalancerConfig
from toy_load_balancer.models import BackendNode, StrategyName
from toy_load_balancer.services.balancer import BackendPool
from toy_load_balancer.services.health import check_pool_once


class StrategyPayload(BaseModel):
    """Payload to update active load balancing strategy."""

    strategy: StrategyName


class BackendPayload(BaseModel):
    """Payload to register an upstream backend URL."""

    url: str
    weight: int = 1


def create_load_balancer_app(
    config: BalancerConfig | None = None,
    pool: BackendPool | None = None,
    upstream_client: httpx.AsyncClient | None = None,
    enable_background_checks: bool = False,
) -> FastAPI:
    """Create the reverse-proxy + health-check FastAPI load balancer."""
    cfg = config or BalancerConfig.from_env()
    lb_pool = pool or BackendPool(cfg.backends, strategy=cfg.strategy)

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        owns_client = upstream_client is None
        client = upstream_client or httpx.AsyncClient(timeout=5.0)
        _app.state.client = client
        stop_event = asyncio.Event()

        async def _health_loop() -> None:
            while not stop_event.is_set():
                with contextlib.suppress(Exception):
                    await check_pool_once(lb_pool, client, cfg)
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop_event.wait(), timeout=cfg.health_interval)

        task = asyncio.create_task(_health_loop()) if enable_background_checks else None
        try:
            yield
        finally:
            stop_event.set()
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            if owns_client:
                await client.aclose()

    app = FastAPI(title="Toy Load Balancer", version="0.1.0", lifespan=lifespan)
    app.state.pool = lb_pool
    app.state.config = cfg

    @app.get("/lb-dashboard", response_class=HTMLResponse)
    def dashboard() -> str:
        m = lb_pool.metrics()
        rows = "".join(
            f"<tr><td>{html.escape(b.url)}</td>"
            f"<td><strong>{'HEALTHY' if b.healthy else 'UNHEALTHY'}</strong></td>"
            f"<td>{b.weight}</td><td>{b.active_connections}</td>"
            f"<td>{b.total_requests}</td><td>{b.total_failures}</td></tr>"
            for b in m.backends
        )
        return (
            "<!doctype html><html><head><meta charset='utf-8'>"
            "<title>Toy Load Balancer</title>"
            "<style>body{font-family:system-ui,sans-serif;max-width:960px;margin:2rem auto;"
            "padding:0 1rem;background:#0f172a;color:#e2e8f0}table{width:100%;"
            "border-collapse:collapse;margin:1rem 0}th,td{border:1px solid #334155;"
            "padding:.55rem;text-align:left}th{background:#1e293b}</style></head><body>"
            "<h1>Toy Load Balancer Control Plane</h1>"
            f"<p>Strategy: <strong>{m.strategy}</strong> | "
            f"Healthy: <strong>{m.healthy_backends}/{m.total_backends}</strong> | "
            f"Total Proxied Requests: <strong>{m.total_requests}</strong></p>"
            "<table><thead><tr><th>Backend URL</th><th>Status</th><th>Weight</th>"
            "<th>Active</th><th>Requests</th><th>Failures</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></body></html>"
        )

    @app.get("/lb-api/stats")
    def get_stats() -> dict[str, object]:
        return lb_pool.metrics().model_dump(mode="json")

    @app.post("/lb-api/strategy")
    def set_strategy(payload: StrategyPayload) -> dict[str, object]:
        lb_pool.strategy = payload.strategy
        return {"strategy": lb_pool.strategy}

    @app.post("/lb-api/backends")
    def add_backend(payload: BackendPayload) -> dict[str, object]:
        node = lb_pool.add_backend(payload.url, weight=payload.weight)
        return node.model_dump(mode="json")

    @app.post("/lb-api/health-check")
    async def trigger_health_check() -> dict[str, object]:
        client: httpx.AsyncClient = getattr(app.state, "client", None) or (
            upstream_client or httpx.AsyncClient(timeout=cfg.health_timeout)
        )
        res = await check_pool_once(lb_pool, client, cfg)
        return {"health": res}

    @app.api_route(
        "/{full_path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"],
    )
    async def proxy(request: Request, full_path: str) -> Response:
        client: httpx.AsyncClient = getattr(app.state, "client", None) or (
            upstream_client or httpx.AsyncClient(timeout=5.0)
        )
        tried: set[str] = set()
        body = await request.body()
        query_str = f"?{request.url.query}" if request.url.query else ""
        fwd_headers = {
            k: v
            for k, v in request.headers.items()
            if k.lower() not in {"host", "content-length", "connection"}
        }

        while True:
            node: BackendNode | None = lb_pool.select_backend(exclude_urls=tried)
            if node is None:
                return JSONResponse(
                    {"error": "No healthy upstream backends available"},
                    status_code=503,
                )
            tried.add(node.url)
            node.active_connections += 1
            node.total_requests += 1
            target_url = f"{node.url}/{full_path}{query_str}"
            try:
                resp = await client.request(
                    method=request.method,
                    url=target_url,
                    headers=fwd_headers,
                    content=body,
                )
                if resp.status_code >= 500:
                    node.total_failures += 1
                    node.last_error = f"Upstream HTTP {resp.status_code}"
                    continue
                out_headers = {
                    k: v
                    for k, v in resp.headers.items()
                    if k.lower() not in {"content-length", "transfer-encoding", "connection"}
                }
                out_headers["X-Upstream-Backend"] = node.url
                return Response(
                    content=resp.content,
                    status_code=resp.status_code,
                    headers=out_headers,
                )
            except httpx.HTTPError as exc:
                node.total_failures += 1
                node.last_error = str(exc)
            finally:
                node.active_connections = max(0, node.active_connections - 1)

    return app
