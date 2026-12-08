"""Toy FastAPI echo backend generator for local testing and multi-server demos."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import JSONResponse


def create_sample_backend(name: str, initially_healthy: bool = True) -> FastAPI:
    """Build a self-contained backend server with `/health`, `/toggle`, and echo routes."""
    app = FastAPI(title=f"Toy Backend ({name})")
    app.state.healthy = initially_healthy
    app.state.hits = 0

    @app.get("/health")
    def health() -> JSONResponse:
        if app.state.healthy:
            return JSONResponse({"backend": name, "status": "ok"}, status_code=200)
        return JSONResponse({"backend": name, "status": "unhealthy"}, status_code=503)

    @app.post("/toggle")
    def toggle(healthy: bool | None = None) -> dict[str, object]:
        app.state.healthy = (not app.state.healthy) if healthy is None else healthy
        return {"backend": name, "healthy": app.state.healthy}

    @app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "DELETE"])
    def handle_any(full_path: str) -> dict[str, object]:
        app.state.hits += 1
        return {
            "backend": name,
            "path": f"/{full_path}",
            "hits": app.state.hits,
        }

    return app
