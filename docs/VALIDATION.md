# 검증 결과

2026-10-12, Python 3.12.14, uv.lock 기준 가상 환경에서 검증했습니다.

실행: `uv sync --frozen --group dev`, `uv run --frozen pytest -q`

결과: 10 passed. Starlette TestClient의 httpx 관련 폐기 예정 경고 1건이 있으며 동작 실패는 없습니다.

검증한 항목:

- 일반 회원가입, 로그인, 역할 임의 지정 차단
- 다른 사용자의 이벤트·이미지·영상 접근 차단, 관리자 API 권한 검사
- 동시 움직임 재전송 중복 방지
- 분석 결과 중복 방지, 실패 후 성공 재시도, 시도 ID 충돌 차단
- 실패율·평균·p95 집계, 피드백 갱신
- 이미지 형식/용량/최대 6장 검사, 중복 이미지 방지
- 단기 영상 ticket, 프레임 수신과 온라인 상태
- 페이지 조회, CORS
- 서버 재시작 후 데이터와 토큰 검증 유지
- 실제 Uvicorn HTTP 연결의 SSE 데이터 수신·마지막 ID 다음부터 이어받기
- 실제 HTTP 연결의 MJPEG multipart 프레임 수신
- 모의 카메라 도구가 HTTP로 이미지·AI 실패·성공 결과 전송
- React 연결 JavaScript 문법 검사

아직 검증하지 않은 항목: 팀원의 실제 Supabase 프로젝트·Auth 계정, 실제 Gemini 호출, 실제 웹캠, React UI의 브라우저 통합, 외부 인터넷 배포. OpenCV 송신 예시는 별도 카메라 환경에서 확인해야 합니다.
