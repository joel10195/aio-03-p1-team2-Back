"""알림 조회, 읽음 처리, SSE 라우터."""

import asyncio
import json
import time
from typing import Annotated
from fastapi import APIRouter, Request, Query, Header, HTTPException
from fastapi.responses import StreamingResponse
from backend.common.dependencies import User, get_supabase
from backend.notifications.repositories.repository import NotificationRepository
from backend.notifications.schemas import NotificationResponse
from backend.notifications.services.notification_service import public_notice

router = APIRouter(prefix="/api/notifications", tags=["알림"])


@router.get("")
async def notifications(
    request: Request,
    user: User,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    page = await NotificationRepository(get_supabase(request).server).notifications_latest(user.id, limit, offset)
    page["items"] = [public_notice(x) for x in page["items"]]
    return page


@router.patch("/{notification_id}/read", response_model=NotificationResponse)
async def read(notification_id: int, request: Request, user: User):
    return await NotificationRepository(get_supabase(request).server).mark_read(user.id, notification_id)


@router.get("/stream")
async def stream(
    request: Request,
    user: User,
    after: int = Query(0, ge=0),
    last_event_id: Annotated[str | None, Header()] = None,
):
    if last_event_id:
        try:
            after = max(after, int(last_event_id))
        except ValueError:
            raise HTTPException(400, "Last-Event-ID는 정수여야 합니다.")

    repository = NotificationRepository(get_supabase(request).server)
    first_items = await repository.notifications(user.id, 100, after)

    async def generate():
        cursor = after
        last_ping = time.monotonic()
        yield ": connected\nretry: 2000\n\n"
        items = first_items
        while not await request.is_disconnected() and time.time() < user.expires_at:
            for item in items:
                cursor = item["id"]
                yield f"id: {cursor}\nevent: notification\ndata: {json.dumps(public_notice(item), ensure_ascii=False)}\n\n"
            if time.monotonic() - last_ping >= 15:
                yield ": heartbeat\n\n"
                last_ping = time.monotonic()
            await asyncio.sleep(0.5)
            if time.time() < user.expires_at and not await request.is_disconnected():
                items = await repository.notifications(user.id, 100, cursor)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-store", "X-Accel-Buffering": "no"},
    )
