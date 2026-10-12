import time
from uuid import UUID
from fastapi import APIRouter, Request, UploadFile, File, HTTPException, Query
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from backend.auth import User, Camera, owned_camera, issue_token, decode_token
from backend.services.image_service import jpeg_from_upload
from backend.services.stream_service import mjpeg

router = APIRouter(prefix="/api/cameras", tags=["실시간 영상"])


@router.post("/{camera_id}/frames")
async def frame(
    camera_id: UUID, request: Request, camera: Camera, file: UploadFile = File()
):
    if camera["id"] != str(camera_id):
        raise HTTPException(404, "카메라를 찾을 수 없습니다.")
    data = await jpeg_from_upload(file)
    request.app.state.frames.put(camera["id"], data)
    await run_in_threadpool(request.app.state.repo.heartbeat, camera["id"])
    return {"status": "ok"}


@router.post("/{camera_id}/stream-ticket")
def stream_ticket(camera_id: UUID, request: Request, user: User):
    camera = owned_camera(request, camera_id, user)
    seconds = min(
        request.app.state.settings.ticket_seconds,
        max(0, int(user.expires_at - time.time())),
    )
    if not seconds:
        raise HTTPException(401, "로그인 토큰을 갱신하세요.")
    token = issue_token(
        request, user.id, scope="stream", seconds=seconds, camera_id=camera["id"]
    )
    return {
        "url": f"/api/cameras/{camera['id']}/stream?ticket={token}",
        "expires_in": seconds,
    }


@router.get("/{camera_id}/stream")
def stream(camera_id: UUID, request: Request, ticket: str = Query(max_length=2048)):
    payload = decode_token(request, ticket, scope="stream")
    camera = request.app.state.repo.camera(str(camera_id))
    if (
        not camera
        or camera["owner_id"] != payload["sub"]
        or payload.get("camera_id") != str(camera_id)
    ):
        raise HTTPException(404, "카메라를 찾을 수 없습니다.")
    value = request.app.state.frames.get(
        str(camera_id), request.app.state.settings.frame_ttl
    )
    if not value:
        raise HTTPException(503, "카메라 영상이 아직 도착하지 않았습니다.")
    return StreamingResponse(
        mjpeg(request, str(camera_id), payload["exp"]),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Accel-Buffering": "no",
        },
    )
