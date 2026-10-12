from datetime import timezone
from fastapi import APIRouter, Request, Query, HTTPException
from pydantic import AwareDatetime
from backend.auth import Admin
from backend.services.image_service import public_camera

router = APIRouter(prefix="/api/admin", tags=["관리자"])


@router.get("/stats")
def stats(
    request: Request,
    admin: Admin,
    since: AwareDatetime | None = None,
    until: AwareDatetime | None = None,
):
    if since and until and since >= until:
        raise HTTPException(400, "since는 until보다 이전이어야 합니다.")
    return request.app.state.repo.stats(
        since.astimezone(timezone.utc).isoformat() if since else None,
        until.astimezone(timezone.utc).isoformat() if until else None,
    )


@router.get("/latency")
def latency(request: Request, admin: Admin):
    data = request.app.state.repo.stats()
    return {
        k: data[k]
        for k in ("attempt_count", "average_latency_ms", "p95_latency_ms", "hourly")
    }


@router.get("/logs")
def logs(
    request: Request,
    admin: Admin,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    return request.app.state.repo.admin_page("analysis_attempts", limit, offset)


@router.get("/feedback")
def feedback(
    request: Request,
    admin: Admin,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    return request.app.state.repo.admin_page("feedback", limit, offset)


@router.get("/cameras")
def cameras(request: Request, admin: Admin):
    return [public_camera(x) for x in request.app.state.repo.cameras()]
