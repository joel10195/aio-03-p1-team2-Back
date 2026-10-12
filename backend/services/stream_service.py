"""현재 프레임 1장만 메모리에 보관. 단일 Uvicorn worker에서 사용합니다."""

import asyncio
import threading
import time


class FrameHub:
    def __init__(self):
        self.frames = {}
        self.lock = threading.Lock()

    def put(self, camera_id, data):
        with self.lock:
            self.frames[camera_id] = (data, time.monotonic())

    def get(self, camera_id, ttl):
        with self.lock:
            value = self.frames.get(camera_id)
            if value and time.monotonic() - value[1] > ttl:
                del self.frames[camera_id]
                value = None
            return value


async def mjpeg(request, camera_id, expires_at):
    last = None
    while not await request.is_disconnected() and time.time() < expires_at:
        value = request.app.state.frames.get(
            camera_id, request.app.state.settings.frame_ttl
        )
        if value and value[1] != last:
            last = value[1]
            yield (
                b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                + str(len(value[0])).encode()
                + b"\r\n\r\n"
                + value[0]
                + b"\r\n"
            )
        await asyncio.sleep(0.1)
