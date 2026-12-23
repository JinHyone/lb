# LINE 커뮤니티 봇 리팩토링 적용본

## 구조

```text
main.py
config.py                 # 기존 배포 호환용 파일 (패키지 설정을 사용)
commands.py               # 기존 배포 호환용 파일
 database.py              # 기존 배포 호환용 파일
line_utils.py             # 기존 배포 호환용 파일
services.py               # 기존 배포 호환용 파일
linebot_app/
  __init__.py
  config.py               # 설정 검증 및 단일 설정 객체
  commands.py             # 명령어 파싱
  database.py             # PostgreSQL 연결/스키마/마이그레이션
  line_utils.py           # LINE 이벤트/시간 유틸리티
  services.py             # 데이터 및 비즈니스 서비스
  line_client.py          # LINE SDK 클라이언트 생명주기
  scheduler.py            # 백그라운드 정리 작업
  exporters.py            # JSON 백업 및 만료 링크
 tests/
```

## 적용

1. 기존 프로젝트를 백업한다.
2. ZIP의 `main.py`, `linebot_app/`, `tests/`를 기존 프로젝트에 덮어쓴다.
3. 기존 `.env`와 PostgreSQL 데이터는 유지한다. `.env.example`은 새 설정 확인용 참고 파일이다.
4. 기존 실행 명령 `uvicorn main:app`을 유지한다.

## 호환성

- 기존 환경변수 이름을 유지한다.
- 기존 PostgreSQL 테이블 및 마이그레이션을 유지하며 DB 초기화/삭제를 수행하지 않는다.
- 활동량 기준/이모티콘은 기존 `bot_metadata` 값이 환경변수 기본값보다 우선한다.
- 명령어 파싱과 기존 웹훅 핸들러의 기능은 유지한다.
- LINE 클라이언트, 스케줄러, 내보내기 처리를 독립 모듈로 분리했다.

## 검증

```bash
python -m compileall -q main.py linebot_app tests
python -m unittest discover -s tests -v
uvicorn main:app --host 0.0.0.0 --port 8000
```

단위 테스트는 외부 LINE API와 실제 PostgreSQL을 호출하지 않는다. 실제 배포 후 `/`와 `/health/db`를 확인하고 테스트 대화방에서 주요 명령어를 점검한다.

## 관리자 대시보드

- `GET /` : 반응형 다크 테마 관리자 대시보드
- `GET /health` : 서비스 상태 확인용 JSON 엔드포인트
- `GET /api/dashboard/summary` : 운영 지표 API (`X-Admin-Token` 필요)
- `POST /admin/cleanup` : 보존 기간이 지난 상세 기록 정리 (`X-Admin-Token` 필요)
- 기본 명령어는 일반 텍스트, 상세 분석은 PNG 이미지로 전송합니다.

대시보드의 운영 지표와 데이터 정리 기능을 사용하려면 Render 환경변수 `ADMIN_API_TOKEN`에 충분히 긴 임의의 비밀 토큰을 설정하세요. 이 값은 브라우저 localStorage/cookie에 저장하지 않고 페이지가 열린 동안 메모리에서만 사용합니다. 기존 `ADMIN_USER_IDS`는 LINE 관리자 명령어 권한에 계속 사용됩니다.

기존 LINE webhook 경로(`/callback`), 키워드 이미지 경로(`/keyword-media/{media_key}`), 데이터 내보내기 경로(`/exports/{token}`), DB 스키마는 변경하지 않았습니다.


## 역할 이모티콘 설정

역할 이모티콘은 코드에 기본값으로 고정하지 않습니다. 방장/관리자는 `/역할설정`으로 현재 설정을 확인하고 `/역할설정 직급 이모티콘`으로 원하는 이모티콘을 지정할 수 있습니다. `/역할설정 직급 초기화`로 제거할 수 있으며, 설정은 PostgreSQL의 `bot_metadata`에 저장됩니다.

## 개인 및 사용자별 통계 명령어

- `/통계 나` : 본인의 누적 채팅 수와 오늘 채팅 수를 표시합니다.
- `/통계 @사용자` : 멘션한 사용자의 누적 채팅 수와 오늘 채팅 수를 표시합니다. 방장 또는 관리자만 사용할 수 있으며, LINE 멘션 메타데이터의 사용자 ID를 기준으로 조회합니다.
- 오늘 채팅 수는 `TIMEZONE` 환경변수의 시간대 기준 자정부터 계산합니다. 기본 시간대는 `Asia/Seoul`입니다.

## 상세 분석 기능
- 관리자 전용: `/유저 @사용자`, `/닉변 @사용자`, `/분석 시간대 [1~90일]`, `/분석`.
- `/분석 설정 켜기`로 관리자방 월요일 자동 발송 활성화 (기본 비활성). 월요일 중 서버가 실행되면 발송을 시도합니다.
- 신규 nickname_history 테이블은 시작 시 자동 생성됩니다. 과거 변경 이력은 복원하지 않습니다. 프로필 캐시 갱신 시 변경을 감지합니다.
- 상세 채팅 분석은 해당 방에 보존된 메시지에 기존 필터를 적용합니다. 기존 본방 누적 통계와는 범위가 다르며 보존 기간 이전 데이터는 포함하지 않습니다.
- 실제 LINE 이미지 전송 및 PostgreSQL 연동은 배포 환경에서 확인해야 합니다. 자동 발송은 DB 선점 방식으로 중복을 줄이지만 발송 중 프로세스 종료 시 누락 가능성이 있습니다.

### PNG 보고서
관리자 전용 `/관리자방설정` (수신할 그룹에서 실행), `확인`, `해제`; `/분석 설정 켜기`로 월요일 자동 발송 활성화. 본방 데이터만 관리자방으로 발송. `/분석 이번주`는 월요일부터 오늘, `/분석 한달`은 오늘 포함 최근 30일(5일 단위 그래프). 수동 조회는 요청한 방에 응답하므로 관리자방에서 사용 권장. 기존 권한 판별 정책 유지. 이미지 URL은 24시간 유효한 비밀 링크이며 링크를 아는 사람은 접근 가능. DB에 저장하며 다음 이미지 생성 시 만료 데이터 삭제. Render Docker 배포는 포함된 Dockerfile 사용; 기존 Python 런타임은 아래 Build Command로 폰트 설치. PUBLIC_BASE_URL 또는 RENDER_EXTERNAL_URL은 공개 HTTPS 주소. 이미지 생성 실패 시 텍스트 대체. 기존 메시지 보존 기간 적용.

`/분석` 또는 `/분석 지난주`는 지난주 분석입니다. 기존 `/주간보고`는 호환용으로 유지합니다. 기간 및 시간대 분석은 `/분석` 명령어로 통일하며 기존 통계 분석 별칭은 제거했습니다.

### 보고서 한글 폰트
Render Python Build Command: `pip install -r requirements.txt && python install_report_fonts.py`
Pretendard 1.3.9 Regular/Bold를 빌드 시 설치합니다. Docker에서도 동일합니다.
기존 REPORT_FONT_PATH가 설정되어 있다면 삭제하여 기본 Pretendard를 사용하세요.
REPORT_FONT_BOLD_PATH는 선택적 굵은 글꼴 경로입니다. 시스템 Noto Sans CJK는 대체 글꼴입니다.

### 본방 분석 및 이모지
`/유저`, `/분석 시간대`는 실행 위치와 무관하게 지정된 본방을 집계합니다. 본방 미설정 시 안내합니다. 기존 Build Command는 그대로 사용하며 Noto Color Emoji 설치를 시도합니다. 다운로드 또는 검증 실패 시 경고를 출력하고 배포를 계속하며, 이모지는 대체 문구로 표시됩니다. 한글 폰트 설치는 필수입니다. 닉네임의 이모지는 별도 렌더링하며 지원되지 않는 경우 대체 문구를 표시합니다. 경고는 본방 경고 기록을 집계합니다.

## 도움말 유지보수 원칙
기능·명령어·권한·집계 범위·설정 변경 시 `linebot_app/help_text.py`의 실제 `/도움말` 및 README를 함께 갱신하고 테스트한다.

`/멘션`과 `/데이터베이스`는 실제 기능을 유지하되 공개 도움말에는 표시하지 않는다.

보고서의 장식체 및 특수 유니코드는 fontTools cmap 검사로 Pretendard → STIX Two Math → Noto Symbols 2 → Noto CJK 순서의 대체 폰트를 선택합니다. 미지원 문자는 NFKC 정규화 후 재시도하며 원본 DB 문자열은 변경하지 않습니다. 선택 폰트 다운로드 실패는 빌드를 중단하지 않습니다. 기존 Build Command를 유지하세요.

### 출력 문구
이미지 레이아웃과 집계 로직은 유지합니다. 사용자 정보의 ‘기록된 채팅’은 남아 있는 상세 채팅 기록 기준이며 전체 누적 통계와 다를 수 있습니다. 시간은 기존 설정을 따르되 보고서에 시간대 표기를 반복하지 않습니다.
