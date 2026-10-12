import hashlib
import secrets
from uuid import UUID
from fastapi import APIRouter, Request, HTTPException
from backend.auth import User, Camera, owned_camera
from backend.schemas import CameraCreate, AwayMode, CameraResponse, CameraCreated
from backend.services.image_service import public_camera

router = APIRouter(prefix="/api/cameras", tags=["카메라"])


@router.post("", response_model=CameraCreated, status_code=201)
def create_camera(payload: CameraCreate, request: Request, user: User):
    key = secrets.token_urlsafe(32)
    camera = request.app.state.repo.create_camera(
        user.id, payload.name, hashlib.sha256(key.encode()).hexdigest()
    )
    return {**public_camera(camera), "camera_key": key}


@router.get("", response_model=list[CameraResponse])
def cameras(request: Request, user: User):
    return [public_camera(x) for x in request.app.state.repo.cameras(user.id)]


@router.patch("/{camera_id}/away-mode", response_model=CameraResponse)
def away(camera_id: UUID, payload: AwayMode, request: Request, user: User):
    owned_camera(request, camera_id, user)
    return public_camera(
        request.app.state.repo.away_mode(str(camera_id), payload.away_mode)
    )


@router.post("/{camera_id}/heartbeat")
def heartbeat(camera_id: UUID, request: Request, camera: Camera):
    if camera["id"] != str(camera_id):
        raise HTTPException(404, "카메라를 찾을 수 없습니다.")
    request.app.state.repo.heartbeat(camera["id"])
    return {"status": "ok"}
