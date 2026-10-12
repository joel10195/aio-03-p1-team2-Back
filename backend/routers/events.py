from datetime import timezone
from typing import Annotated, Literal
from uuid import UUID
from pathlib import Path
from fastapi import APIRouter, Request, HTTPException, Query, UploadFile, File, Form
from fastapi.responses import FileResponse
from pydantic import AwareDatetime
from starlette.concurrency import run_in_threadpool
from backend.auth import User, Camera, owned_event, camera_event
from backend.schemas import MotionCreate, AnalysisCreate, EventResponse
from backend.services.image_service import prepare_images, public_event

router = APIRouter(tags=["이벤트"])


@router.post("/api/events/motion", response_model=EventResponse, status_code=201)
def motion(payload: MotionCreate, request: Request, camera: Camera):
    if str(payload.camera_id) != camera["id"]:
        raise HTTPException(404, "카메라를 찾을 수 없습니다.")
    return public_event(request.app.state.repo.create_motion(camera, payload))


@router.post("/api/events/{event_id}/analysis", response_model=EventResponse)
def analysis(event_id: UUID, payload: AnalysisCreate, request: Request, camera: Camera):
    event = camera_event(request, event_id, camera)
    return public_event(request.app.state.repo.add_analysis(event, payload))


@router.post(
    "/api/events/{event_id}/images", response_model=EventResponse, status_code=201
)
async def images(
    event_id: UUID,
    request: Request,
    camera: Camera,
    files: Annotated[list[UploadFile], File()],
    captured_at: Annotated[AwareDatetime, Form()],
):
    event = await run_in_threadpool(camera_event, request, event_id, camera)
    prepared = await prepare_images(
        files,
        event["id"],
        request.app.state.settings.data_dir,
        captured_at.astimezone(timezone.utc).isoformat(),
    )
    value = await run_in_threadpool(
        request.app.state.repo.add_images, event["id"], prepared
    )
    return public_event(value)


@router.get("/api/events")
def events(
    request: Request,
    user: User,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    camera_id: UUID | None = None,
    status: Literal["pending", "completed", "failed"] | None = None,
):
    page = request.app.state.repo.events(
        user.id, limit, offset, str(camera_id) if camera_id else None, status
    )
    page["items"] = [public_event(x) for x in page["items"]]
    return page


@router.get("/api/events/{event_id}", response_model=EventResponse)
def event(event_id: UUID, request: Request, user: User):
    return public_event(owned_event(request, event_id, user))


@router.get("/api/images/{image_id}", tags=["이미지"])
def image(image_id: UUID, request: Request, user: User):
    value = request.app.state.repo.image(str(image_id))
    if not value or value["owner_id"] != user.id:
        raise HTTPException(404, "이미지를 찾을 수 없습니다.")
    if not Path(value["path"]).is_file():
        raise HTTPException(404, "이미지 파일이 없습니다.")
    return FileResponse(
        value["path"],
        media_type="image/jpeg",
        headers={"Cache-Control": "private, no-store"},
    )
