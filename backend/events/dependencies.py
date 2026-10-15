"""피드백 작성 시 기존 이벤트의 사용자 소유권을 검사합니다."""

from fastapi import HTTPException


def owned_event(request, event_id, user):
    event = request.app.state.repo.events_repo.event(str(event_id))
    if not event or event["owner_id"] != user.id:
        raise HTTPException(404, "이벤트를 찾을 수 없습니다.")
    return event
