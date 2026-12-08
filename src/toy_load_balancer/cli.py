"""Typer + Rich CLI for starting the reverse-proxy load balancer and running failover demos."""

from __future__ import annotations

import asyncio
from typing import Annotated

import httpx
import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from toy_load_balancer.config import BalancerConfig
from toy_load_balancer.models import StrategyName
from toy_load_balancer.services.balancer import BackendPool
from toy_load_balancer.services.health import check_pool_once
from toy_load_balancer.services.sample_backends import create_sample_backend
from toy_load_balancer.web import create_load_balancer_app

app = typer.Typer(
    name="toy-lb",
    help="Round-robin & health-checked L7 reverse-proxy load balancer.",
    no_args_is_help=True,
)
console = Console()


@app.command()
def serve(
    host: Annotated[str, typer.Option()] = "127.0.0.1",
    port: Annotated[int, typer.Option()] = 8090,
    strategy: Annotated[StrategyName, typer.Option()] = "round_robin",
    backend: Annotated[list[str] | None, typer.Option("--backend")] = None,
) -> None:
    """Start the load balancer reverse proxy + `/lb-dashboard` UI."""
    cfg = BalancerConfig.from_env().model_copy(
        update={
            "host": host,
            "port": port,
            "strategy": strategy,
            **({"backends": backend} if backend else {}),
        }
    )
    web_app = create_load_balancer_app(config=cfg, enable_background_checks=True)
    uvicorn.run(web_app, host=host, port=port)


@app.command()
def demo() -> None:
    """Run an offline in-process 3-backend round-robin + health failover demonstration."""

    async def _demo() -> None:
        apps = {
            "http://backend-1": create_sample_backend("backend-1"),
            "http://backend-2": create_sample_backend("backend-2"),
            "http://backend-3": create_sample_backend("backend-3"),
        }

        async def _dispatch(req: httpx.Request) -> httpx.Response:
            base = f"{req.url.scheme}://{req.url.host}"
            target_app = apps[base]
            transport = httpx.ASGITransport(app=target_app)
            async with httpx.AsyncClient(transport=transport, base_url=base) as sub:
                return await sub.request(
                    req.method, req.url.raw_path.decode("ascii"), content=req.content
                )

        async with httpx.AsyncClient(transport=httpx.MockTransport(_dispatch)) as client:
            cfg = BalancerConfig(
                backends=list(apps.keys()),
                unhealthy_threshold=1,
                healthy_threshold=1,
            )
            pool = BackendPool(cfg.backends, strategy="round_robin")
            lb_app = create_load_balancer_app(config=cfg, pool=pool, upstream_client=client)

            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=lb_app),
                base_url="http://lb.local",
            ) as lb_client:
                hits1 = [(await lb_client.get("/ping")).json()["backend"] for _ in range(6)]
                console.print(f"[green]Round-robin across 3 healthy nodes:[/green] {hits1}")

                # Fail backend-2 and run health probe
                apps["http://backend-2"].state.healthy = False
                await check_pool_once(pool, client, cfg)
                hits2 = [(await lb_client.get("/ping")).json()["backend"] for _ in range(4)]
                console.print(f"[yellow]After backend-2 unhealthy failover:[/yellow] {hits2}")

                table = Table(title="Pool Telemetry")
                table.add_column("Backend")
                table.add_column("Healthy")
                table.add_column("Requests", justify="right")
                for n in pool.nodes:
                    table.add_row(n.url, "yes" if n.healthy else "NO", str(n.total_requests))
                console.print(table)

    asyncio.run(_demo())
