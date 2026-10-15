from __future__ import annotations

from typing import TYPE_CHECKING

from backend.vision.repositories.motion_repository import MotionRepository
from backend.vision.services.motion_runtime import LocalMotionRuntime

if TYPE_CHECKING:
    from motion_person import FramePreview


class MotionPreviewService:
    def __init__(self, repository: MotionRepository, runtime: LocalMotionRuntime):
        self.repository = repository
        self.runtime = runtime

    def get(self, run_id: str, owner_id: str) -> FramePreview:
        self.repository.get_run(run_id, owner_id)
        return self.runtime.preview(run_id)
