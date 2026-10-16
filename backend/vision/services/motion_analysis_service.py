from backend.vision.config import VisionSettings
from backend.vision.models.analyses import DEFAULT_ANALYSIS_QUESTION
from backend.vision.models.common import DataObject
from backend.vision.repositories.async_motion_repository import AsyncMotionRepository


class MotionAnalysisService:
    def __init__(self, repository: AsyncMotionRepository, settings: VisionSettings):
        self.repository = repository
        self.settings = settings

    async def get_question(self, owner_id: str) -> DataObject:
        return await self.repository.get_question(owner_id) or {
            "question": DEFAULT_ANALYSIS_QUESTION,
            "updated_at": None,
        }

    async def save_question(self, owner_id: str, question: str) -> DataObject:
        return await self.repository.save_question(owner_id, question.strip())

    async def create(self, part_id: str, owner_id: str, question: str) -> DataObject:
        return await self.repository.create_analysis(
            part_id, owner_id, question, self.settings.gemini_model
        )

    async def get(self, analysis_id: str, owner_id: str) -> DataObject:
        return await self.repository.get_analysis(analysis_id, owner_id)

    async def list(self, part_id: str, owner_id: str, limit: int) -> list[DataObject]:
        return await self.repository.list_analyses(part_id, owner_id, limit)

    async def get_event(self, event_id: str, owner_id: str) -> DataObject:
        event = await self.repository.get_event(event_id, owner_id)
        response = {"event_id": event_id}
        if event["capture_state"] != "closed":
            return {**response, "status": event["capture_state"]}
        final_index = event["final_part_index"]
        if final_index == 1:
            sources = await self.repository.event_part_analyses(event_id)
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
            await self.repository.get_event_synthesis(event_id) if final_index else None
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
