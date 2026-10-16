import io
import threading
import uuid
import warnings

from PIL import Image, UnidentifiedImageError

from backend.vision.errors import ApplicationError
from backend.vision.models.common import DataObject
from backend.vision.models.runs import RunCreate
from backend.vision.repositories.motion_repository import MotionRepository
from backend.vision.services.browser_motion import (
    INPUT_FPS,
    MAX_FRAME_BYTES,
    MAX_FRAME_PIXELS,
)
from backend.vision.services.motion_runtime import LocalMotionRuntime


class MotionRunService:
    def __init__(
        self,
        repository: MotionRepository,
        runtime: LocalMotionRuntime,
        *,
        lock=None,
    ):
        self.repository = repository
        self.runtime = runtime
        # 동시 시작 요청의 확인·등록·엔진 시작을 한 요청씩 처리합니다.
        self._lock = lock if lock is not None else threading.Lock()

    def create(self, request: RunCreate, owner_id: str) -> DataObject:
        with self._lock:
            self.repository.camera(str(request.camera_id), owner_id)
            self.runtime.check_capacity(str(request.camera_id))
            config = request.model_dump(mode="json", exclude={"camera_id"})
            config["input"] = {"kind": "browser", "fps": INPUT_FPS}
            run_id = uuid.uuid4().hex
            self.repository.create_run(run_id, str(request.camera_id), config)
            try:
                self.runtime.start(run_id, request)
            except Exception as exc:
                self.repository.finish_run(
                    run_id, "failed", str(exc)[:1000] or "감지를 시작하지 못했습니다."
                )
                raise
            return self.get(run_id, owner_id)

    def get(self, run_id: str, owner_id: str) -> DataObject:
        run = self.repository.get_run(run_id, owner_id)
        run.update(self.runtime.state(run_id))
        return run

    def list(self, owner_id: str, limit: int) -> list[DataObject]:
        return self.repository.list_runs(owner_id, limit)

    def stop(self, run_id: str, owner_id: str) -> DataObject:
        with self._lock:
            self.repository.get_run(run_id, owner_id)
            if self.runtime.is_active(run_id):
                self.repository.stop_run(run_id)
                self.runtime.stop(run_id)
            run = self.get(run_id, owner_id)
            return {"id": run_id, "status": run["status"]}

    def submit_frame(
        self,
        run_id: str,
        owner_id: str,
        data: bytes,
        sequence_no: int,
        timestamp_sec: float,
    ) -> DataObject:
        # 프레임은 DB에 저장하지 않습니다. 요청마다 실행의 소유권만 확인합니다.
        self.repository.get_run(run_id, owner_id)
        if len(data) > MAX_FRAME_BYTES:
            raise ApplicationError(
                "FRAME_TOO_LARGE", "JPEG는 5 MiB 이하여야 합니다.", 413
            )
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(data)) as image:
                    if image.format != "JPEG":
                        raise ValueError("JPEG required")
                    if image.width * image.height > MAX_FRAME_PIXELS:
                        raise ValueError("pixel limit")
                    image.load()
                    # OpenCV/YOLO가 사용하는 BGR로 변환합니다. 해상도는 유지합니다.
                    import numpy as np

                    frame = np.asarray(image.convert("RGB"))[:, :, ::-1].copy()
        except (
            ValueError,
            OSError,
            UnidentifiedImageError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
        ) as exc:
            raise ApplicationError(
                "INVALID_FRAME", "유효한 JPEG(최대 1,600만 픽셀)를 보내세요.", 422
            ) from exc
        return self.runtime.submit(run_id, frame, sequence_no, timestamp_sec)
