"""관리자 피드백 조회 라우터."""

from fastapi import APIRouter, Request, Query
from backend.admin.dependencies import Admin

router = APIRouter(prefix="/api/admin", tags=["관리자"])


@router.get("/feedback")
def feedback(
    request: Request,
    admin: Admin,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    return request.app.state.repo.admin_repo.feedback_page(limit, offset)
