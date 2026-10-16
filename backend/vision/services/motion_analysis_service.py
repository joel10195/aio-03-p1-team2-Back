from backend.config import Settings
from backend.vision.models.analyses import DEFAULT_ANALYSIS_QUESTION
from backend.vision.models.common import DataObject
from backend.vision.repositories.motion_repository import MotionRepository


class MotionAnalysisService:
    def __init__(self, repository: MotionRepository, settings: Settings):
        self.repository = repository
        self.settings = settings

    def get_question(self, owner_id: str) -> DataObject:
        return self.repository.get_question(owner_id) or {
            "question": DEFAULT_ANALYSIS_QUESTION,
            "updated_at": None,
        }

    def save_question(self, owner_id: str, question: str) -> DataObject:
        return self.repository.save_question(owner_id, question.strip())

    def create(self, part_id: str, owner_id: str, question: str) -> DataObject:
        # 요청을 DB에 등록합니다. 실제 AI 호출은 분석 담당이 따로 처리합니다.
        return self.repository.create_analysis(
            part_id, owner_id, question, self.settings.gemini_model
        )

    def get(self, analysis_id: str, owner_id: str) -> DataObject:
        return self.repository.get_analysis(analysis_id, owner_id)

    def list(self, part_id: str, owner_id: str, limit: int) -> list[DataObject]:
        return self.repository.list_analyses(part_id, owner_id, limit)

    def get_event(self, event_id: str, owner_id: str) -> DataObject:
        event = self.repository.get_event(event_id, owner_id)
        response = {"event_id": event_id}
        if event["capture_state"] != "closed":
            return {**response, "status": event["capture_state"]}
        final_index = event["final_part_index"]
        if final_index == 1:
            sources = self.repository.event_part_analyses(event_id)
            if not sources or sources[0]["analysis_id"] is None:
                return {**response, "status": "waiting", "basis": "part"}
            source = sources[0]
            return {
                **source,
                **response,
                "basis": "part",
                "status": "waiting"
                if source["status"] == "queued"
                else source["status"],
            }
        synthesis = (
            self.repository.get_event_synthesis(event_id) if final_index else None
        )
        if synthesis is None:
            return {
                **response,
                "status": "waiting",
                "basis": "synthesis" if final_index else None,
            }
        return {
            **synthesis,
            **response,
            "analysis_id": synthesis["id"],
            "basis": "synthesis",
        }
