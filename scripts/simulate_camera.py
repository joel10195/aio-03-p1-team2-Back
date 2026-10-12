"""카메라/Gemini가 없어도 HTTP API 전체 흐름을 확인하는 도구. 가상 결과입니다."""

import argparse
import io
import time
from datetime import datetime, timezone
from getpass import getpass
from uuid import uuid4
import httpx
from PIL import Image, ImageDraw


def checked(response):
    response.raise_for_status()
    return response.json()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--username", default="demo_user")
    parser.add_argument(
        "--register",
        action="store_true",
        help="처음 실행할 때 새 일반 사용자 계정을 생성",
    )
    parser.add_argument("--stream-seconds", type=int, default=30)
    args = parser.parse_args()
    password = getpass("테스트 사용자 비밀번호 (10글자 이상): ")
    with httpx.Client(base_url=args.base_url, timeout=15) as client:
        if args.register:
            checked(
                client.post(
                    "/api/auth/register",
                    json={"username": args.username, "password": password},
                )
            )
        token = checked(
            client.post(
                "/api/auth/login",
                json={"username": args.username, "password": password},
            )
        )["access_token"]
        user_headers = {"Authorization": "Bearer " + token}
        camera = checked(
            client.post(
                "/api/cameras", headers=user_headers, json={"name": "가상 거실 카메라"}
            )
        )
        cid = camera["id"]
        key_headers = {"X-Camera-Key": camera["camera_key"]}
        checked(
            client.patch(
                f"/api/cameras/{cid}/away-mode",
                headers=user_headers,
                json={"away_mode": True},
            )
        )
        event = checked(
            client.post(
                "/api/events/motion",
                headers=key_headers,
                json={
                    "camera_id": cid,
                    "client_event_id": str(uuid4()),
                    "detected_at": datetime.now(timezone.utc).isoformat(),
                },
            )
        )
        eid = event["id"]
        files = []
        for n in range(6):
            image = Image.new("RGB", (640, 360), (20, 30 + n * 20, 70))
            draw = ImageDraw.Draw(image)
            draw.text((30, 30), f"SIMULATED CAMERA - frame {n + 1}", fill="white")
            draw.rectangle((50 + n * 50, 130, 100 + n * 50, 230), fill="orange")
            data = io.BytesIO()
            image.save(data, "JPEG")
            files.append(("files", (f"{n}.jpg", data.getvalue(), "image/jpeg")))
        checked(
            client.post(
                f"/api/events/{eid}/images",
                headers=key_headers,
                files=files,
                data={"captured_at": datetime.now(timezone.utc).isoformat()},
            )
        )
        checked(
            client.post(
                f"/api/events/{eid}/analysis",
                headers=key_headers,
                json={
                    "attempt_id": str(uuid4()),
                    "status": "failed",
                    "latency_ms": 1000,
                    "error_code": "test_timeout",
                    "error_message": "가상 실패 후 재시도 테스트",
                    "http_status": 504,
                },
            )
        )
        checked(
            client.post(
                f"/api/events/{eid}/analysis",
                headers=key_headers,
                json={
                    "attempt_id": str(uuid4()),
                    "status": "completed",
                    "latency_ms": 2400,
                    "has_person": True,
                    "activity": "사람이 거실에서 걷는 행동 (가상 데이터)",
                    "risk_level": "caution",
                    "summary": "사람이 거실에서 이동하고 있습니다. (가상 분석)",
                    "object_changes": [
                        {
                            "object": "지갑",
                            "change": "기존 위치에서 확인되지 않음 (가상 분석)",
                            "verified": False,
                        }
                    ],
                },
            )
        )
        print("가상 이벤트 생성 완료:", eid)
        print("웹 영상 중계 테스트용 프레임을 전송합니다. 카메라 ID:", cid)
        print(
            "카메라 키는 화면에 출력하지 않습니다. 실제 카메라 키는 POST /api/cameras 응답에서 확인하세요."
        )
        start = time.monotonic()
        index = 0
        try:
            while time.monotonic() - start < args.stream_seconds:
                checked(
                    client.post(
                        f"/api/cameras/{cid}/frames",
                        headers=key_headers,
                        files={"file": files[index % 6][1]},
                    )
                )
                index += 1
                time.sleep(0.2)
        except KeyboardInterrupt:
            pass
        print("이벤트 목록과 알림은 서버에 저장되었습니다.")


if __name__ == "__main__":
    main()
