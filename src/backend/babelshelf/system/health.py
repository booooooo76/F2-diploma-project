"""``GET /health`` — перевірка стану для синтетичного моніторингу (API-REQ-29, SRS-NFR-REL-01)."""

import asyncio
import logging
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from babelshelf.shared.infrastructure import Probe
from babelshelf.shared.problems import problem_response

router = APIRouter(tags=["system"])
logger = logging.getLogger("babelshelf.health")


class HealthStatus(BaseModel):
    status: Literal["ok"]


async def _run(name: str, probe: Probe, timeout_s: float) -> bool:
    try:
        await asyncio.wait_for(probe(), timeout=timeout_s)
    except Exception:
        logger.warning("Health probe failed: %s", name, exc_info=True)
        return False
    return True


@router.get(
    "/health",
    operation_id="getHealth",
    response_model=HealthStatus,
    responses={503: {"description": "Залежність недоступна"}},
)
async def get_health(request: Request) -> HealthStatus | JSONResponse:
    probes: dict[str, Probe] = request.app.state.probes
    timeout_s: float = request.app.state.settings.health_probe_timeout_s
    results = await asyncio.gather(
        *(_run(name, probe, timeout_s) for name, probe in probes.items())
    )
    failed = [name for name, ok in zip(probes, results, strict=True) if not ok]
    if failed:
        return problem_response(
            503,
            detail="Unavailable: " + ", ".join(sorted(failed)),
            headers={"Retry-After": "5"},
        )
    return HealthStatus(status="ok")
