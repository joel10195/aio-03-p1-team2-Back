"""로그인·알림·피드백 저장소를 공유 DB에 연결합니다."""

from backend.login.repositories.repository import LoginRepository
from backend.events.repositories.repository import EventRepository
from backend.notifications.repositories.repository import NotificationRepository
from backend.feedback.repositories.repository import FeedbackRepository
from backend.admin.repositories.repository import AdminRepository


class Repository:
    def __init__(self, db):
        self.db = db
        self.login_repo = LoginRepository(db)
        self.events_repo = EventRepository(db)
        self.notifications_repo = NotificationRepository(db)
        self.feedback_repo = FeedbackRepository(db)
        self.admin_repo = AdminRepository(db)

        # 기존 관리자 생성 스크립트의 사용자 저장소 호출을 지원합니다.
        self.create_user = self.login_repo.create_user
        self.user_by_name = self.login_repo.user_by_name
        self.user_by_id = self.login_repo.user_by_id
