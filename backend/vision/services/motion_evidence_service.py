from backend.vision.models.common import DataObject
from backend.vision.repositories.motion_repository import MotionRepository
from backend.vision.services.motion_storage import SupabasePhotoStore


class MotionEvidenceService:
    def __init__(self, repository: MotionRepository, files: SupabasePhotoStore):
        self.repository = repository
        self.files = files

    def list_events(
        self, owner_id: str, run_id: str | None, limit: int
    ) -> list[DataObject]:
        return self.repository.list_events(owner_id, run_id, limit)

    def get_event(self, event_id: str, owner_id: str) -> DataObject:
        return self.repository.get_event(event_id, owner_id)

    def list_parts(
        self, event_id: str, owner_id: str, after: int, limit: int
    ) -> list[DataObject]:
        return self.repository.list_parts(event_id, owner_id, after, limit)

    def get_part(self, part_id: str, owner_id: str) -> DataObject:
        part = self.repository.get_part(part_id, owner_id)
        part["photos"] = [
            {**photo, "content_url": f"/api/motion/photos/{photo['id']}/content"}
            for photo in self.repository.list_photos(part_id)
        ]
        return part

    def content(self, photo_id: str, owner_id: str) -> bytes:
        photo = self.repository.get_photo(photo_id, owner_id)
        return self.files.content(photo)
