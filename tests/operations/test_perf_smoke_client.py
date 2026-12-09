"""The concurrency probe must drive one running ASGI app without serializing its requests."""

import asyncio
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from scripts.perf_smoke import run_http


def test_concurrent_probe_uses_one_lifespan_and_overlapping_requests():
    state = {"starts": 0, "stops": 0, "active": 0, "peak": 0}

    @asynccontextmanager
    async def lifespan(app):
        state["starts"] += 1
        yield
        state["stops"] += 1

    app = FastAPI(lifespan=lifespan)
    router = APIRouter()

    @router.get("/evidence")
    async def evidence():
        state["active"] += 1
        state["peak"] = max(state["peak"], state["active"])
        try:
            await asyncio.sleep(0.01)
            return {"ready": True}
        finally:
            state["active"] -= 1

    app.include_router(router)
    latencies, errors, wall = run_http(app, {}, [("GET", "/evidence", None)], threads=4, per_thread=4)

    assert len(latencies) == 16 and errors == 0 and wall > 0
    assert state["starts"] == state["stops"] == 1
    assert state["active"] == 0 and state["peak"] > 1


def test_probe_still_counts_missing_routes_as_errors():
    latencies, errors, _ = run_http(FastAPI(), {}, [("GET", "/missing", None)], threads=4, per_thread=2)
    assert latencies == [] and errors == 8
