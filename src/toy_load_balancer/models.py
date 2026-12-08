"""Pydantic models for upstream backends, health status, and routing strategies."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

StrategyName = Literal["round_robin", "weighted_round_robin", "least_connections"]


class BackendNode(BaseModel):
    """State and runtime telemetry for a single upstream server."""

    url: str
    weight: int = Field(default=1, ge=1)
    healthy: bool = True
    active_connections: int = 0
    total_requests: int = 0
    total_failures: int = 0
    consecutive_failures: int = 0
    consecutive_successes: int = 0
    last_checked: datetime | None = None
    last_error: str | None = None


class BalancerMetrics(BaseModel):
    """Aggregate control-plane status returned by `/lb-api/stats`."""

    strategy: StrategyName
    healthy_backends: int
    total_backends: int
    total_requests: int
    backends: list[BackendNode]
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
