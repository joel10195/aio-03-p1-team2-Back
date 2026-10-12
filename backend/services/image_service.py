"""업로드 이미지를 검사하고 JPEG로 변환합니다. 원본 파일명은 사용하지 않습니다."""

import hashlib
import io
import warnings
from pathlib import Path
from uuid import uuid4
from PIL import Image, ImageOps, UnidentifiedImageError
from fastapi import HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 12_000_000


async def read_limited(upload: UploadFile):
    chunks, size = [], 0
    try:
        while data := await upload.read(64 * 1024):
            size += len(data)
            if size > MAX_BYTES:
                raise HTTPException(413, "이미지 1장당 최대 5MB입니다.")
            chunks.append(data)
    finally:
        await upload.close()
    if not size:
        raise HTTPException(400, "빈 파일입니다.")
    return b"".join(chunks)


def normalize_image(data: bytes):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                if (
                    image.format not in {"JPEG", "PNG"}
                    or image.width * image.height > MAX_PIXELS
                ):
                    raise HTTPException(
                        400, "JPEG/PNG 및 최대 1200만 픽셀만 허용합니다."
                    )
                image.load()
                image = ImageOps.exif_transpose(image).convert("RGB")
                image.thumbnail((1920, 1080))
                output = io.BytesIO()
                image.save(output, "JPEG", quality=85)
                return output.getvalue()
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise HTTPException(400, "정상적인 이미지 파일이 아닙니다.")


async def jpeg_from_upload(upload):
    return await run_in_threadpool(normalize_image, await read_limited(upload))


async def prepare_images(uploads, event_id, data_dir, captured_at):
    if not 1 <= len(uploads) <= 6:
        raise HTTPException(400, "1~6장을 업로드하세요.")
    results = []
    try:
        for upload in uploads:
            data = await jpeg_from_upload(upload)
            digest = hashlib.sha256(data).hexdigest()
            path = Path(data_dir) / "images" / event_id / (digest + ".jpg")
            results.append(
                {
                    "id": str(uuid4()),
                    "content_hash": digest,
                    "captured_at": captured_at,
                    "path": str(path),
                    "data": data,
                }
            )
    finally:
        for upload in uploads:
            await upload.close()
    return results


def public_event(event):
    result = dict(event)
    result["images"] = [
        {
            "id": x["id"],
            "url": f"/api/images/{x['id']}",
            "captured_at": x["captured_at"],
        }
        for x in event.get("images", [])
    ]
    return result


def public_camera(camera):
    import datetime

    result = {k: v for k, v in camera.items() if k != "key_hash"}
    stamp = camera.get("last_seen_at")
    result["online"] = bool(
        stamp
        and (
            datetime.datetime.now(datetime.timezone.utc)
            - datetime.datetime.fromisoformat(stamp)
        ).total_seconds()
        < 30
    )
    return result
