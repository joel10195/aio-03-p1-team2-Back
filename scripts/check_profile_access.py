# [03-18-01] 환경 변수 조회 모듈 가져오기
# 기능: Python 표준 라이브러리인 os 모듈을 가져옵니다.
# 수행 이유: 환경 변수에 저장된 Supabase URL과 공개 API 키를 읽기 위해서입니다.
import os

# [03-18-02] 비밀번호 숨김 입력 함수 가져오기
# 기능: getpass 모듈에서 getpass 함수를 가져옵니다.
# 수행 이유: 비밀번호를 코드에 저장하거나 화면에 표시하지 않고 입력받기 위해서입니다.
from getpass import getpass

# [03-18-03] HTTP 요청 패키지 가져오기
# 기능: 외부 패키지인 httpx를 가져옵니다.
# 수행 이유: Supabase에 로그인·조회·수정 요청을 보내기 위해서입니다.
import httpx

# [03-18-04] .env 로딩 함수 가져오기
# 기능: python-dotenv 패키지의 dotenv 모듈에서 load_dotenv 함수를 가져옵니다.
# 수행 이유: .env에 작성한 설정을 환경 변수로 불러오기 위해서입니다.
from dotenv import load_dotenv


# [03-18-05] .env 설정 불러오기
# 기능: 현재 작업 폴더의 .env 파일을 읽습니다.
# 수행 이유: URL과 API 키를 코드에 직접 작성하지 않고 설정 파일로 관리하기 위해서입니다.
# 실행 위치: pyproject.toml과 .env가 있는 프로젝트 루트에서 실행합니다.
load_dotenv(".env")

# [03-18-06] Supabase 연결 정보 읽기
# 기능: 환경 변수에서 프로젝트 주소와 공개 API 키를 읽어 변수에 저장합니다.
# 수행 이유: 요청을 보낼 프로젝트와 프로젝트 접근에 사용할 키를 준비하기 위해서입니다.
supabase_url = os.getenv("SUPABASE_URL")
supabase_key = os.getenv("SUPABASE_ANON_KEY")

# [03-18-07] 연결 설정 누락 검사
# 기능: URL이나 공개 API 키가 없거나 빈 문자열이면 실행을 종료합니다.
# 수행 이유: 잘못된 주소로 요청하거나 키 없이 요청하는 것을 방지하기 위해서입니다.
if not supabase_url or not supabase_key:
    raise SystemExit("Supabase URL과 공개 API 키를 .env에 설정하세요.")


# [03-18-08] A 계정 이메일 입력
# 기능: 이메일을 입력받고 앞뒤 공백을 제거합니다.
# 수행 이유: 테스트할 계정을 지정하고 실수로 입력한 앞뒤 공백을 정리하기 위해서입니다.
email = input("A 계정 이메일: ").strip()

# [03-18-09] A 계정 비밀번호 입력
# 기능: 입력한 비밀번호를 화면에 표시하지 않고 변수에 저장합니다.
# 수행 이유: 비밀번호 노출을 줄이면서 실제 계정으로 로그인하기 위해서입니다.
# 비밀번호의 공백은 실제 값일 수 있으므로 strip()으로 제거하지 않습니다.
password = getpass("A 계정 비밀번호: ")

# [03-18-10] 입력 단계 완료 안내
# 기능: 설정과 계정 입력이 끝났다는 문구를 출력합니다.
# 수행 이유: 현재 진행 단계를 알리되 API 키와 비밀번호를 노출하지 않기 위해서입니다.
# 이 문구는 아직 로그인에 성공했다는 뜻은 아닙니다.
print("연결 설정 및 계정 입력 완료")


# [03-18-11] 로그인 API 주소 만들기
# 기능: 프로젝트 주소 끝의 /를 제거하고 Auth 토큰 발급 경로를 연결합니다.
# 수행 이유: 주소에 /가 중복되지 않도록 정리하고 정확한 로그인 API를 호출하기 위해서입니다.
login_url = supabase_url.rstrip("/") + "/auth/v1/token"

# [03-18-12] A 계정 로그인 요청
# 기능: 이메일과 비밀번호를 Supabase Auth에 POST 요청으로 보냅니다.
# 수행 이유: A 계정을 인증하고 이후 RLS 검증에 사용할 사용자 토큰을 받기 위해서입니다.
response = httpx.post(
    login_url,

    # 비밀번호 기반 인증 방식으로 토큰을 요청합니다.
    params={"grant_type": "password"},

    # 프로젝트 공개 API 키를 전달합니다.
    # 사용자 인증 토큰과는 다른 값입니다.
    headers={"apikey": supabase_key},

    # 입력한 이메일과 비밀번호를 JSON 본문으로 전달합니다.
    json={"email": email, "password": password},

    # HTTP 요청의 타임아웃을 설정합니다.
    timeout=10.0,
)

# [03-18-13] 로그인 실패 처리
# 기능: 상태 코드가 200이 아니면 오류 코드와 상태 코드를 출력하고 종료합니다.
# 수행 이유: 로그인 실패 상태에서 프로필 조회·수정을 진행하지 않기 위해서입니다.
# 민감한 정보가 포함될 수 있는 응답 전체는 출력하지 않습니다.
if response.status_code != 200:
    error_code = response.json().get("error_code", "unknown")
    print("로그인 실패:", response.status_code, error_code)
    raise SystemExit("로그인 정보를 확인하세요.")

# [03-18-14] 로그인 응답 변환
# 기능: 성공 응답의 JSON을 Python 딕셔너리로 변환합니다.
# 수행 이유: 응답 안의 인증 토큰과 사용자 정보를 키로 꺼내기 위해서입니다.
login_data = response.json()

# [03-18-15] 사용자 인증 토큰 보관
# 기능: 로그인 응답에서 access_token을 꺼냅니다.
# 수행 이유: 이후 요청이 A 계정의 요청임을 Supabase에 전달하기 위해서입니다.
# 이 값은 출력하거나 소스 코드에 저장하지 않습니다.
access_token = login_data["access_token"]

# [03-18-16] 사용자 UUID 보관
# 기능: 로그인 응답의 user 정보에서 id를 꺼냅니다.
# 수행 이유: 조회·수정할 프로필이 실제 A 계정의 것인지 비교하기 위해서입니다.
user_id = login_data["user"]["id"]

# [03-18-17] 로그인 성공 안내
# 기능: A 계정 인증이 성공했다는 문구를 출력합니다.
# 수행 이유: 프로필 검증을 진행할 준비가 됐음을 확인하기 위해서입니다.
print("A 계정 로그인 성공")


# [03-18-18] A 계정으로 프로필 목록 조회
# 기능: 사용자 인증 토큰으로 notecam.profiles를 GET 요청합니다.
# 수행 이유: ID 필터 없이도 RLS가 본인 프로필만 반환하는지 확인하기 위해서입니다.
profile_response = httpx.get(
    supabase_url.rstrip("/") + "/rest/v1/profiles",
    headers={
        # 프로젝트 공개 API 키를 전달합니다.
        "apikey": supabase_key,

        # A 계정으로 요청해 사용자 RLS 정책을 적용받습니다.
        "Authorization": f"Bearer {access_token}",

        # GET 요청에서 사용할 스키마를 지정합니다.
        "Accept-Profile": "notecam",
    },
    params={
        # 검증에 필요한 컬럼만 반환받습니다.
        "select": "id,display_name,is_active,created_at,updated_at",
    },
    timeout=10.0,
)

# [03-18-19] 프로필 조회 실패 처리
# 기능: 조회 응답이 200이 아니면 상태 코드를 출력하고 종료합니다.
# 수행 이유: 조회에 실패한 응답을 정상 프로필 데이터로 처리하지 않기 위해서입니다.
if profile_response.status_code != 200:
    print("프로필 조회 실패:", profile_response.status_code)
    raise SystemExit("프로필 조회 요청을 확인하세요.")

# [03-18-20] 조회 응답 변환
# 기능: JSON 응답을 프로필 딕셔너리들의 리스트로 변환합니다.
# 수행 이유: 반환된 행의 개수와 내용을 검사하기 위해서입니다.
profiles = profile_response.json()

# [03-18-21] 조회된 프로필 수 검사
# 기능: 반환된 행이 정확히 한 개인지 확인합니다.
# 수행 이유: 본인 프로필이 누락됐거나 다른 프로필까지 반환됐는지 감지하기 위해서입니다.
if len(profiles) != 1:
    print("조회된 프로필 수:", len(profiles))
    raise SystemExit("본인 프로필 한 개가 반환되는지 확인하세요.")

# [03-18-22] 본인 프로필 꺼내기
# 기능: 프로필 목록의 첫 번째 행을 변수에 저장합니다.
# 수행 이유: 위에서 한 행임을 확인했으므로 해당 행을 검증과 수정의 기준으로 쓰기 위해서입니다.
my_profile = profiles[0]

# [03-18-23] 프로필 소유자 검사
# 기능: 반환된 프로필 ID와 로그인 사용자의 UUID를 비교합니다.
# 수행 이유: 한 행이 반환됐더라도 그것이 다른 사용자의 행이면 검증 실패이기 때문입니다.
if my_profile["id"] != user_id:
    raise SystemExit("다른 사용자의 프로필이 반환되었습니다.")

# [03-18-24] 본인 프로필 조회 성공 안내
# 기능: 조회 검증 결과와 표시 이름을 출력합니다.
# 수행 이유: 본인의 행을 정상적으로 조회했음을 확인하기 위해서입니다.
print("A 계정 본인 프로필 조회 성공:", my_profile["display_name"])


# [03-18-25] 수정 전 시각 보관
# 기능: 조회한 프로필의 updated_at을 변수에 저장합니다.
# 수행 이유: 수정 후 시각과 비교해 DB 트리거가 실행됐는지 확인하기 위해서입니다.
previous_updated_at = my_profile["updated_at"]

# [03-18-26] 새 이름 준비
# 기능: 변경할 테스트 이름을 지정합니다.
# 수행 이유: 요청한 이름과 실제 저장된 이름이 일치하는지 검증하기 위해서입니다.
new_name = "테스트회원A수정"

# [03-18-27] 본인 이름 수정 요청
# 기능: A 계정의 프로필에서 display_name만 PATCH 요청으로 수정합니다.
# 수행 이유: 본인 수정 RLS와 이름 컬럼의 수정 권한이 실제로 동작하는지 확인하기 위해서입니다.
update_response = httpx.patch(
    supabase_url.rstrip("/") + "/rest/v1/profiles",
    headers={
        # 프로젝트 공개 API 키를 전달합니다.
        "apikey": supabase_key,

        # A 계정 권한으로 수정 요청을 보냅니다.
        "Authorization": f"Bearer {access_token}",

        # PATCH 요청에서 사용할 스키마를 지정합니다.
        "Content-Profile": "notecam",

        # 수정된 행을 반환받아 실제 저장 결과를 검사합니다.
        "Prefer": "return=representation",
    },
    params={
        # A 계정 UUID와 같은 프로필을 수정 대상으로 선택합니다.
        # 이 필터와 별도로 RLS도 소유권을 검사합니다.
        "id": f"eq.{user_id}",
    },
    json={
        # 이름만 보냅니다.
        # updated_at은 요청에 넣지 않고 DB 트리거가 갱신하도록 합니다.
        "display_name": new_name,
    },
    timeout=10.0,
)

# [03-18-28] 수정 요청 실패 처리
# 기능: 응답 상태 코드가 200이 아니면 안내하고 종료합니다.
# 수행 이유: HTTP 요청 실패와 실제 수정 결과 검증을 구분하기 위해서입니다.
if update_response.status_code != 200:
    print("이름 수정 실패:", update_response.status_code)
    raise SystemExit("이름 수정 요청을 확인하세요.")

# [03-18-29] 수정 응답 변환
# 기능: 수정 응답의 JSON을 행 목록으로 변환합니다.
# 수행 이유: 수정된 행의 개수와 저장된 값을 확인하기 위해서입니다.
updated_profiles = update_response.json()

# [03-18-30] 실제 수정 건수 검사
# 기능: 수정 결과에 정확히 한 행이 있는지 확인합니다.
# 수행 이유: HTTP 200이어도 필터나 RLS 때문에 수정된 행이 없을 수 있기 때문입니다.
if len(updated_profiles) != 1:
    raise SystemExit("프로필 한 개가 수정됐는지 확인하세요.")

# [03-18-31] 수정된 프로필 꺼내기
# 기능: 수정 결과 목록에서 첫 번째 행을 꺼냅니다.
# 수행 이유: 저장된 이름과 수정 시각을 개별적으로 검사하기 위해서입니다.
updated_profile = updated_profiles[0]

# [03-18-32] 이름 저장 결과 검사
# 기능: 응답의 이름이 요청한 새 이름과 같은지 확인합니다.
# 수행 이유: 요청 성공뿐 아니라 실제 값의 반영까지 검증하기 위해서입니다.
if updated_profile["display_name"] != new_name:
    raise SystemExit("수정된 이름이 요청한 값과 다릅니다.")

# [03-18-33] 수정 시각 자동 갱신 검사
# 기능: 수정 후 updated_at이 수정 전 값과 달라졌는지 확인합니다.
# 수행 이유: 코드에서 시각을 보내지 않아도 DB 트리거가 기록했는지 검증하기 위해서입니다.
if updated_profile["updated_at"] == previous_updated_at:
    raise SystemExit("수정 시각이 갱신되지 않았습니다.")

# [03-18-34] 최종 검증 결과 출력
# 기능: 이름 수정과 수정 시각 갱신의 성공을 안내합니다.
# 수행 이유: 이번 단계의 두 검증이 모두 통과했음을 확인하기 위해서입니다.
# 비밀번호와 인증 토큰은 출력하지 않습니다.
print("A 계정 이름 수정 성공:", updated_profile["display_name"])
print("수정 시각 자동 갱신 확인")# [03-18-01] 환경 변수 조회 모듈 가져오기
# 기능: Python 표준 라이브러리인 os 모듈을 가져옵니다.
# 수행 이유: 환경 변수에 저장된 Supabase URL과 공개 API 키를 읽기 위해서입니다.
import os

# [03-18-02] 비밀번호 숨김 입력 함수 가져오기
# 기능: getpass 모듈에서 getpass 함수를 가져옵니다.
# 수행 이유: 비밀번호를 코드에 저장하거나 화면에 표시하지 않고 입력받기 위해서입니다.
from getpass import getpass

# [03-18-03] HTTP 요청 패키지 가져오기
# 기능: 외부 패키지인 httpx를 가져옵니다.
# 수행 이유: Supabase에 로그인·조회·수정 요청을 보내기 위해서입니다.
import httpx

# [03-18-04] .env 로딩 함수 가져오기
# 기능: python-dotenv 패키지의 dotenv 모듈에서 load_dotenv 함수를 가져옵니다.
# 수행 이유: .env에 작성한 설정을 환경 변수로 불러오기 위해서입니다.
from dotenv import load_dotenv


# [03-18-05] .env 설정 불러오기
# 기능: 현재 작업 폴더의 .env 파일을 읽습니다.
# 수행 이유: URL과 API 키를 코드에 직접 작성하지 않고 설정 파일로 관리하기 위해서입니다.
# 실행 위치: pyproject.toml과 .env가 있는 프로젝트 루트에서 실행합니다.
load_dotenv(".env")

# [03-18-06] Supabase 연결 정보 읽기
# 기능: 환경 변수에서 프로젝트 주소와 공개 API 키를 읽어 변수에 저장합니다.
# 수행 이유: 요청을 보낼 프로젝트와 프로젝트 접근에 사용할 키를 준비하기 위해서입니다.
supabase_url = os.getenv("SUPABASE_URL")
supabase_key = os.getenv("SUPABASE_ANON_KEY")

# [03-18-07] 연결 설정 누락 검사
# 기능: URL이나 공개 API 키가 없거나 빈 문자열이면 실행을 종료합니다.
# 수행 이유: 잘못된 주소로 요청하거나 키 없이 요청하는 것을 방지하기 위해서입니다.
if not supabase_url or not supabase_key:
    raise SystemExit("Supabase URL과 공개 API 키를 .env에 설정하세요.")


# [03-18-08] A 계정 이메일 입력
# 기능: 이메일을 입력받고 앞뒤 공백을 제거합니다.
# 수행 이유: 테스트할 계정을 지정하고 실수로 입력한 앞뒤 공백을 정리하기 위해서입니다.
email = input("A 계정 이메일: ").strip()

# [03-18-09] A 계정 비밀번호 입력
# 기능: 입력한 비밀번호를 화면에 표시하지 않고 변수에 저장합니다.
# 수행 이유: 비밀번호 노출을 줄이면서 실제 계정으로 로그인하기 위해서입니다.
# 비밀번호의 공백은 실제 값일 수 있으므로 strip()으로 제거하지 않습니다.
password = getpass("A 계정 비밀번호: ")

# [03-18-10] 입력 단계 완료 안내
# 기능: 설정과 계정 입력이 끝났다는 문구를 출력합니다.
# 수행 이유: 현재 진행 단계를 알리되 API 키와 비밀번호를 노출하지 않기 위해서입니다.
# 이 문구는 아직 로그인에 성공했다는 뜻은 아닙니다.
print("연결 설정 및 계정 입력 완료")


# [03-18-11] 로그인 API 주소 만들기
# 기능: 프로젝트 주소 끝의 /를 제거하고 Auth 토큰 발급 경로를 연결합니다.
# 수행 이유: 주소에 /가 중복되지 않도록 정리하고 정확한 로그인 API를 호출하기 위해서입니다.
login_url = supabase_url.rstrip("/") + "/auth/v1/token"

# [03-18-12] A 계정 로그인 요청
# 기능: 이메일과 비밀번호를 Supabase Auth에 POST 요청으로 보냅니다.
# 수행 이유: A 계정을 인증하고 이후 RLS 검증에 사용할 사용자 토큰을 받기 위해서입니다.
response = httpx.post(
    login_url,

    # 비밀번호 기반 인증 방식으로 토큰을 요청합니다.
    params={"grant_type": "password"},

    # 프로젝트 공개 API 키를 전달합니다.
    # 사용자 인증 토큰과는 다른 값입니다.
    headers={"apikey": supabase_key},

    # 입력한 이메일과 비밀번호를 JSON 본문으로 전달합니다.
    json={"email": email, "password": password},

    # HTTP 요청의 타임아웃을 설정합니다.
    timeout=10.0,
)

# [03-18-13] 로그인 실패 처리
# 기능: 상태 코드가 200이 아니면 오류 코드와 상태 코드를 출력하고 종료합니다.
# 수행 이유: 로그인 실패 상태에서 프로필 조회·수정을 진행하지 않기 위해서입니다.
# 민감한 정보가 포함될 수 있는 응답 전체는 출력하지 않습니다.
if response.status_code != 200:
    error_code = response.json().get("error_code", "unknown")
    print("로그인 실패:", response.status_code, error_code)
    raise SystemExit("로그인 정보를 확인하세요.")

# [03-18-14] 로그인 응답 변환
# 기능: 성공 응답의 JSON을 Python 딕셔너리로 변환합니다.
# 수행 이유: 응답 안의 인증 토큰과 사용자 정보를 키로 꺼내기 위해서입니다.
login_data = response.json()

# [03-18-15] 사용자 인증 토큰 보관
# 기능: 로그인 응답에서 access_token을 꺼냅니다.
# 수행 이유: 이후 요청이 A 계정의 요청임을 Supabase에 전달하기 위해서입니다.
# 이 값은 출력하거나 소스 코드에 저장하지 않습니다.
access_token = login_data["access_token"]

# [03-18-16] 사용자 UUID 보관
# 기능: 로그인 응답의 user 정보에서 id를 꺼냅니다.
# 수행 이유: 조회·수정할 프로필이 실제 A 계정의 것인지 비교하기 위해서입니다.
user_id = login_data["user"]["id"]

# [03-18-17] 로그인 성공 안내
# 기능: A 계정 인증이 성공했다는 문구를 출력합니다.
# 수행 이유: 프로필 검증을 진행할 준비가 됐음을 확인하기 위해서입니다.
print("A 계정 로그인 성공")


# [03-18-18] A 계정으로 프로필 목록 조회
# 기능: 사용자 인증 토큰으로 notecam.profiles를 GET 요청합니다.
# 수행 이유: ID 필터 없이도 RLS가 본인 프로필만 반환하는지 확인하기 위해서입니다.
profile_response = httpx.get(
    supabase_url.rstrip("/") + "/rest/v1/profiles",
    headers={
        # 프로젝트 공개 API 키를 전달합니다.
        "apikey": supabase_key,

        # A 계정으로 요청해 사용자 RLS 정책을 적용받습니다.
        "Authorization": f"Bearer {access_token}",

        # GET 요청에서 사용할 스키마를 지정합니다.
        "Accept-Profile": "notecam",
    },
    params={
        # 검증에 필요한 컬럼만 반환받습니다.
        "select": "id,display_name,is_active,created_at,updated_at",
    },
    timeout=10.0,
)

# [03-18-19] 프로필 조회 실패 처리
# 기능: 조회 응답이 200이 아니면 상태 코드를 출력하고 종료합니다.
# 수행 이유: 조회에 실패한 응답을 정상 프로필 데이터로 처리하지 않기 위해서입니다.
if profile_response.status_code != 200:
    print("프로필 조회 실패:", profile_response.status_code)
    raise SystemExit("프로필 조회 요청을 확인하세요.")

# [03-18-20] 조회 응답 변환
# 기능: JSON 응답을 프로필 딕셔너리들의 리스트로 변환합니다.
# 수행 이유: 반환된 행의 개수와 내용을 검사하기 위해서입니다.
profiles = profile_response.json()

# [03-18-21] 조회된 프로필 수 검사
# 기능: 반환된 행이 정확히 한 개인지 확인합니다.
# 수행 이유: 본인 프로필이 누락됐거나 다른 프로필까지 반환됐는지 감지하기 위해서입니다.
if len(profiles) != 1:
    print("조회된 프로필 수:", len(profiles))
    raise SystemExit("본인 프로필 한 개가 반환되는지 확인하세요.")

# [03-18-22] 본인 프로필 꺼내기
# 기능: 프로필 목록의 첫 번째 행을 변수에 저장합니다.
# 수행 이유: 위에서 한 행임을 확인했으므로 해당 행을 검증과 수정의 기준으로 쓰기 위해서입니다.
my_profile = profiles[0]

# [03-18-23] 프로필 소유자 검사
# 기능: 반환된 프로필 ID와 로그인 사용자의 UUID를 비교합니다.
# 수행 이유: 한 행이 반환됐더라도 그것이 다른 사용자의 행이면 검증 실패이기 때문입니다.
if my_profile["id"] != user_id:
    raise SystemExit("다른 사용자의 프로필이 반환되었습니다.")

# [03-18-24] 본인 프로필 조회 성공 안내
# 기능: 조회 검증 결과와 표시 이름을 출력합니다.
# 수행 이유: 본인의 행을 정상적으로 조회했음을 확인하기 위해서입니다.
print("A 계정 본인 프로필 조회 성공:", my_profile["display_name"])


# [03-18-25] 수정 전 시각 보관
# 기능: 조회한 프로필의 updated_at을 변수에 저장합니다.
# 수행 이유: 수정 후 시각과 비교해 DB 트리거가 실행됐는지 확인하기 위해서입니다.
previous_updated_at = my_profile["updated_at"]

# [03-18-26] 새 이름 준비
# 기능: 변경할 테스트 이름을 지정합니다.
# 수행 이유: 요청한 이름과 실제 저장된 이름이 일치하는지 검증하기 위해서입니다.
new_name = "테스트회원A수정"

# [03-18-27] 본인 이름 수정 요청
# 기능: A 계정의 프로필에서 display_name만 PATCH 요청으로 수정합니다.
# 수행 이유: 본인 수정 RLS와 이름 컬럼의 수정 권한이 실제로 동작하는지 확인하기 위해서입니다.
update_response = httpx.patch(
    supabase_url.rstrip("/") + "/rest/v1/profiles",
    headers={
        # 프로젝트 공개 API 키를 전달합니다.
        "apikey": supabase_key,

        # A 계정 권한으로 수정 요청을 보냅니다.
        "Authorization": f"Bearer {access_token}",

        # PATCH 요청에서 사용할 스키마를 지정합니다.
        "Content-Profile": "notecam",

        # 수정된 행을 반환받아 실제 저장 결과를 검사합니다.
        "Prefer": "return=representation",
    },
    params={
        # A 계정 UUID와 같은 프로필을 수정 대상으로 선택합니다.
        # 이 필터와 별도로 RLS도 소유권을 검사합니다.
        "id": f"eq.{user_id}",
    },
    json={
        # 이름만 보냅니다.
        # updated_at은 요청에 넣지 않고 DB 트리거가 갱신하도록 합니다.
        "display_name": new_name,
    },
    timeout=10.0,
)

# [03-18-28] 수정 요청 실패 처리
# 기능: 응답 상태 코드가 200이 아니면 안내하고 종료합니다.
# 수행 이유: HTTP 요청 실패와 실제 수정 결과 검증을 구분하기 위해서입니다.
if update_response.status_code != 200:
    print("이름 수정 실패:", update_response.status_code)
    raise SystemExit("이름 수정 요청을 확인하세요.")

# [03-18-29] 수정 응답 변환
# 기능: 수정 응답의 JSON을 행 목록으로 변환합니다.
# 수행 이유: 수정된 행의 개수와 저장된 값을 확인하기 위해서입니다.
updated_profiles = update_response.json()

# [03-18-30] 실제 수정 건수 검사
# 기능: 수정 결과에 정확히 한 행이 있는지 확인합니다.
# 수행 이유: HTTP 200이어도 필터나 RLS 때문에 수정된 행이 없을 수 있기 때문입니다.
if len(updated_profiles) != 1:
    raise SystemExit("프로필 한 개가 수정됐는지 확인하세요.")

# [03-18-31] 수정된 프로필 꺼내기
# 기능: 수정 결과 목록에서 첫 번째 행을 꺼냅니다.
# 수행 이유: 저장된 이름과 수정 시각을 개별적으로 검사하기 위해서입니다.
updated_profile = updated_profiles[0]

# [03-18-32] 이름 저장 결과 검사
# 기능: 응답의 이름이 요청한 새 이름과 같은지 확인합니다.
# 수행 이유: 요청 성공뿐 아니라 실제 값의 반영까지 검증하기 위해서입니다.
if updated_profile["display_name"] != new_name:
    raise SystemExit("수정된 이름이 요청한 값과 다릅니다.")

# [03-18-33] 수정 시각 자동 갱신 검사
# 기능: 수정 후 updated_at이 수정 전 값과 달라졌는지 확인합니다.
# 수행 이유: 코드에서 시각을 보내지 않아도 DB 트리거가 기록했는지 검증하기 위해서입니다.
if updated_profile["updated_at"] == previous_updated_at:
    raise SystemExit("수정 시각이 갱신되지 않았습니다.")

# [03-18-34] 최종 검증 결과 출력
# 기능: 이름 수정과 수정 시각 갱신의 성공을 안내합니다.
# 수행 이유: 이번 단계의 두 검증이 모두 통과했음을 확인하기 위해서입니다.
# 비밀번호와 인증 토큰은 출력하지 않습니다.
print("A 계정 이름 수정 성공:", updated_profile["display_name"])
print("수정 시각 자동 갱신 확인")

# [03-19-01] B 계정 정보 입력
# 기능: 두 번째 테스트 계정의 이메일과 비밀번호를 입력받습니다.
# 수행 이유: A와 다른 사용자 권한으로 접근 제한을 검증하기 위해서입니다.
b_email = input("B 계정 이메일: ").strip()
b_password = getpass("B 계정 비밀번호: ")

# [03-19-02] B 계정 로그인
# 기능: B 계정의 이메일과 비밀번호로 로그인 요청을 보냅니다.
# 수행 이유: A의 토큰이 아닌 B의 토큰으로 조회해야 타인 접근을 검증할 수 있습니다.
b_response = httpx.post(
    login_url,
    params={"grant_type": "password"},
    headers={"apikey": supabase_key},
    json={"email": b_email, "password": b_password},
    timeout=10.0,
)

# [03-19-03] B 로그인 실패 처리
# 기능: 로그인 응답이 200이 아니면 상태 코드를 출력하고 종료합니다.
# 수행 이유: 인증 실패를 프로필 접근 차단 성공으로 잘못 판단하지 않기 위해서입니다.
if b_response.status_code != 200:
    print("B 계정 로그인 실패:", b_response.status_code)
    raise SystemExit("B 계정 로그인 정보를 확인하세요.")

# [03-19-04] B 인증 정보 보관
# 기능: 로그인 응답에서 B의 토큰과 UUID를 꺼냅니다.
# 수행 이유: 요청자와 조회 대상이 서로 다른 사람인지 확인하기 위해서입니다.
b_login_data = b_response.json()
b_access_token = b_login_data["access_token"]
b_user_id = b_login_data["user"]["id"]

# [03-19-05] 서로 다른 계정인지 확인
# 기능: A와 B의 UUID가 같으면 실행을 종료합니다.
# 수행 이유: 같은 계정으로는 타인 접근 차단을 검증할 수 없기 때문입니다.
if b_user_id == user_id:
    raise SystemExit("B에는 A와 다른 테스트 계정을 입력하세요.")

# [03-19-06] B 계정으로 A 프로필 조회 시도
# 기능: B의 토큰을 보내면서 조회 대상 ID는 A의 UUID로 지정합니다.
# 수행 이유: 타인의 ID를 직접 지정해도 RLS가 해당 행을 숨기는지 확인하기 위해서입니다.
b_profile_response = httpx.get(
    supabase_url.rstrip("/") + "/rest/v1/profiles",
    headers={
        "apikey": supabase_key,

        # 요청자는 B 계정입니다.
        "Authorization": f"Bearer {b_access_token}",

        "Accept-Profile": "notecam",
    },
    params={
        "select": "id,display_name",

        # 조회 대상은 A 계정입니다.
        "id": f"eq.{user_id}",
    },
    timeout=10.0,
)

# [03-19-07] 조회 요청 자체의 성공 확인
# 기능: HTTP 200이 아니면 검증을 중단합니다.
# 수행 이유: 인증·설정 오류 때문에 조회가 실패한 것을 RLS 성공으로 오인하지 않기 위해서입니다.
if b_profile_response.status_code != 200:
    print("B 조회 요청 실패:", b_profile_response.status_code)
    raise SystemExit("요청 오류를 먼저 확인하세요.")

# [03-19-08] 타인 데이터가 숨겨졌는지 확인
# 기능: 응답 목록에 행이 하나라도 있으면 검증 실패로 종료합니다.
# 수행 이유: B에게 A의 프로필이 반환되면 소유권 제한이 동작하지 않은 것입니다.
b_profiles = b_profile_response.json()

if len(b_profiles) != 0:
    raise SystemExit("접근 제한 검증 실패: B에게 A의 프로필이 반환됐습니다.")

# [03-19-09] 조회 차단 검증 성공 안내
# 기능: HTTP 200과 빈 결과가 확인됐음을 출력합니다.
# 수행 이유: 요청은 유효하지만 타인 행은 RLS로 숨겨졌음을 알리기 위해서입니다.
print("B 계정의 A 프로필 조회 차단 확인: 결과 0건")