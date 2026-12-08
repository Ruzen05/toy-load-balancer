"""Configuration loader for Toy Load Balancer."""

from __future__ import annotations

import os

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from toy_load_balancer.models import StrategyName

load_dotenv()


class BalancerConfig(BaseModel):
    """Runtime settings for proxy host, upstream pool, health check intervals, and thresholds."""

    host: str = "127.0.0.1"
    port: int = Field(default=8090, ge=0, le=65535)
    strategy: StrategyName = "round_robin"
    health_interval: float = Field(default=3.0, gt=0.0)
    health_path: str = "/health"
    health_timeout: float = Field(default=1.5, gt=0.0)
    unhealthy_threshold: int = Field(default=2, ge=1)
    healthy_threshold: int = Field(default=1, ge=1)
    backends: list[str] = Field(
        default_factory=lambda: [
            "http://127.0.0.1:9001",
            "http://127.0.0.1:9002",
            "http://127.0.0.1:9003",
        ]
    )

    @classmethod
    def from_env(cls) -> BalancerConfig:
        """Build configuration from environment variables."""
        raw_b = os.getenv(
            "LB_BACKENDS",
            "http://127.0.0.1:9001,http://127.0.0.1:9002,http://127.0.0.1:9003",
        )
        urls = [u.strip().rstrip("/") for u in raw_b.split(",") if u.strip()]
        strat = os.getenv("LB_STRATEGY", "round_robin").strip().lower()
        if strat not in {"round_robin", "weighted_round_robin", "least_connections"}:
            strat = "round_robin"
        return cls(
            host=os.getenv("LB_HOST", "127.0.0.1"),
            port=int(os.getenv("LB_PORT", "8090")),
            strategy=strat,  # type: ignore[arg-type]
            health_interval=float(os.getenv("LB_HEALTH_INTERVAL", "3.0")),
            health_path=os.getenv("LB_HEALTH_PATH", "/health"),
            backends=urls,
        )
