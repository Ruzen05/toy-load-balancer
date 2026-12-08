"""Load balancing pool manager: round-robin, weighted round-robin, and least-connections."""

from __future__ import annotations

import itertools
from collections.abc import Iterable

from toy_load_balancer.models import BackendNode, BalancerMetrics, StrategyName


class BackendPool:
    """Thread-safe / async-safe backend pool selector with pluggable strategies."""

    def __init__(
        self,
        backends: Iterable[str | BackendNode],
        strategy: StrategyName = "round_robin",
    ) -> None:
        self.nodes: list[BackendNode] = [
            b if isinstance(b, BackendNode) else BackendNode(url=b.rstrip("/")) for b in backends
        ]
        self.strategy: StrategyName = strategy
        self._rr_counter = itertools.count(0)
        self._wrr_counter = itertools.count(0)

    def add_backend(self, url: str, weight: int = 1) -> BackendNode:
        """Register or replace an upstream node in the pool."""
        clean = url.rstrip("/")
        for node in self.nodes:
            if node.url == clean:
                node.weight = weight
                return node
        node = BackendNode(url=clean, weight=weight)
        self.nodes.append(node)
        return node

    def remove_backend(self, url: str) -> bool:
        """Remove a backend URL from the pool."""
        clean = url.rstrip("/")
        before = len(self.nodes)
        self.nodes = [n for n in self.nodes if n.url != clean]
        return len(self.nodes) < before

    def healthy_nodes(self) -> list[BackendNode]:
        """Return currently healthy backends."""
        return [n for n in self.nodes if n.healthy]

    def select_backend(self, exclude_urls: set[str] | None = None) -> BackendNode | None:
        """Choose the next healthy backend using the active routing strategy."""
        excluded = exclude_urls or set()
        candidates = [n for n in self.nodes if n.healthy and n.url not in excluded]
        if not candidates:
            return None

        if self.strategy == "least_connections":
            return min(
                candidates,
                key=lambda n: (n.active_connections, n.total_requests),
            )

        if self.strategy == "weighted_round_robin":
            expanded: list[BackendNode] = []
            for n in candidates:
                expanded.extend([n] * max(1, n.weight))
            idx = next(self._wrr_counter) % len(expanded)
            return expanded[idx]

        # Standard Round-Robin
        idx = next(self._rr_counter) % len(candidates)
        return candidates[idx]

    def metrics(self) -> BalancerMetrics:
        """Return pool snapshot for monitoring dashboards and APIs."""
        return BalancerMetrics(
            strategy=self.strategy,
            healthy_backends=sum(1 for n in self.nodes if n.healthy),
            total_backends=len(self.nodes),
            total_requests=sum(n.total_requests for n in self.nodes),
            backends=[n.model_copy() for n in self.nodes],
        )
