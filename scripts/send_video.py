"""원철 팀원의 송신 참고 코드. 웹캠 또는 동영상 프레임을 서버로 전송합니다."""

import argparse
import os
import time
import cv2
import httpx


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--camera-id", required=True)
    p.add_argument("--source", default="0", help="0: 웹캠, 그 외: 로컬 동영상 경로")
    p.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = p.parse_args()
    key = os.getenv("CAMERA_KEY")
    if not key:
        raise SystemExit("PowerShell에서 $env:CAMERA_KEY를 설정하세요.")
    source = int(args.source) if args.source.isdecimal() else args.source
    capture = cv2.VideoCapture(source)
    if not capture.isOpened():
        raise SystemExit("카메라/동영상을 열 수 없습니다.")
    # 파일 영상은 프레임을 건너뛰며 원본 재생 시간에 맞춰 약 5fps로 보냅니다.
    file_source = not isinstance(source, int)
    start = time.monotonic()
    fps = capture.get(cv2.CAP_PROP_FPS) or 30
    try:
        with httpx.Client(base_url=args.base_url, timeout=10) as client:
            while True:
                tick = time.monotonic()
                if file_source:
                    capture.set(cv2.CAP_PROP_POS_FRAMES, int((tick - start) * fps))
                success, frame = capture.read()
                if not success:
                    break
                width = frame.shape[1]
                if width > 960:
                    frame = cv2.resize(frame, (960, int(frame.shape[0] * 960 / width)))
                ok, encoded = cv2.imencode(
                    ".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75]
                )
                if ok:
                    r = client.post(
                        f"/api/cameras/{args.camera_id}/frames",
                        headers={"X-Camera-Key": key},
                        files={"file": ("frame.jpg", encoded.tobytes(), "image/jpeg")},
                    )
                    r.raise_for_status()
                time.sleep(max(0, 0.2 - (time.monotonic() - tick)))
    except KeyboardInterrupt:
        pass
    finally:
        capture.release()


if __name__ == "__main__":
    main()
