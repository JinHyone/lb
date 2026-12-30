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

- `GET /` : React 기반 반응형 관리자 대시보드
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
- 기본 관리자 전용: `/유저 @사용자`, `/닉변 @사용자`, `/분석 시간대 [1~90일]`, `/분석`.
- `/분석 설정 켜기`로 관리자방 월요일 자동 발송 활성화 (기본 비활성). 월요일 중 서버가 실행되면 발송을 시도합니다.
- 신규 nickname_history 테이블은 시작 시 자동 생성됩니다. 과거 변경 이력은 복원하지 않습니다. 프로필 캐시 갱신 시 변경을 감지합니다.
- 상세 채팅 분석은 해당 방에 보존된 메시지에 기존 필터를 적용합니다. 기존 본방 누적 통계와는 범위가 다르며 보존 기간 이전 데이터는 포함하지 않습니다.
- 실제 LINE 이미지 전송 및 PostgreSQL 연동은 배포 환경에서 확인해야 합니다. 자동 발송은 DB 선점 방식으로 중복을 줄이지만 발송 중 프로세스 종료 시 누락 가능성이 있습니다.

### PNG 보고서
관리자 전용 `/관리자방설정` (수신할 그룹에서 실행), `확인`, `해제`; `/분석 설정 켜기`로 월요일 자동 발송 활성화. 본방 데이터만 관리자방으로 발송. `/분석 이번주`는 월요일부터 오늘, `/분석 한달`은 오늘 포함 최근 30일(5일 단위 그래프). 수동 조회는 요청한 방에 응답하므로 관리자방에서 사용 권장. 기존 권한 판별 정책 유지. 이미지 URL은 24시간 유효한 비밀 링크이며 링크를 아는 사람은 접근 가능. DB에 저장하며 다음 이미지 생성 시 만료 데이터 삭제. Render Docker 배포는 포함된 Dockerfile 사용; 기존 Python 런타임은 아래 Build Command로 폰트 설치. PUBLIC_BASE_URL 또는 RENDER_EXTERNAL_URL은 공개 HTTPS 주소. 이미지 생성 실패 시 텍스트 대체. 기존 메시지 보존 기간 적용.

`/분석`은 이번 주, `/분석 지난주`는 지난주 분석입니다. 기존 `/주간보고`는 호환용으로 유지합니다. 기간 및 시간대 분석은 `/분석` 명령어로 통일하며 기존 통계 분석 별칭은 제거했습니다.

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

## 명령어 정비

`/설정`으로 본방·관리자방·주간 보고 상태를 확인합니다. `/설정 본방`, `/설정 관리자방`, `/설정 주간보고 켜기/끄기`, `/설정 환영`, `/설정 역할`, `/설정 권한`, `/설정 소통`을 지원하며 기존 명령어도 유지합니다. `/도움말 통계`, `/도움말 분석`, `/도움말 관리`, `/도움말 설정`은 실제 권한에 따라 표시됩니다. 숨김 명령어는 도움말에서 제외합니다. 자동 주간 보고 및 기존 `/주간보고`는 지난주 기준입니다. DB 스키마와 이미지 디자인은 변경하지 않았습니다.

### 추가 개선 (1차)
- `/검색 닉네임`: 관리자 전용, 현재 및 과거 이름 부분 검색, 최대 20건 표시. 검색 결과는 조회용이며 멘션을 대체하지 않습니다.
- `/도움말 검색어`: 권한에 맞는 명령어 검색. `/설정 소통 확인` 등 조회 별칭 추가.
- 이번 주 비교는 지난주 동일 요일·시간까지의 기록을 사용합니다. 활동 인원 변화 및 상위 10% 채팅 비중 표시.
- 관리자 토큰으로 본방 최근 7일 활동 그래프 조회. 기존 시간대 히트맵 유지.
- 채팅 조회 복합 인덱스 추가. 기존 이벤트 중복 방지 및 주간 보고 발송 선점 유지.

## 2차 개선
- `/검색 닉네임` 후 같은 방에서 같은 관리자가 5분 내 `/유저 1`, `/닉변 1` 사용 가능. 새 검색은 이전 목록을 대체합니다.
- 설정 확인은 `조회`, `상태` 별칭을 지원합니다. 본방 및 주간보고는 개별 값을 표시합니다.
- 주간/30일 보고서에 순위 변화 및 최초 기록 입장 후 7일 이내 활동 비율을 표시합니다. 7일 관찰이 끝난 사용자만 분모에 포함합니다. 사용자 보고서는 최근 7일 활동 일수와 연속 활동 일수를 표시합니다. 보존된 기록에 한정됩니다.
- 관리자 웹 사용자 검색, 닉네임/입퇴장/본방 경고 조회 및 주요 설정 상태 조회를 추가했습니다. 읽기 전용입니다.
- 이미지 렌더 결과는 프로세스 내 최대 16개 캐시합니다. 실제 LINE/DB/Render 통합 검증은 별도로 필요합니다.

### 분석 이미지 가독성 개선
- 기간별 활동 분석: 2×2 핵심 지표, 이전 기간 비교 선 그래프, 활동 순위 및 관리 현황.
- 시간대 분석: 3시간 단위 채팅량과 24시간×7요일 히트맵.

### 미니멀 분석 이미지
`/분석` 및 자동 주간보고는 흰 배경, 회색 KPI 카드, 기간 비교 선 그래프, 상위 5명 활동 순위, 운영 현황을 표시합니다. `/분석 시간대`는 24시간 막대 그래프와 7×24 히트맵을 표시합니다. 미활동 인원은 정확한 구성원 집계가 없어 표시하지 않습니다. 기존 사용자·닉네임 보고서는 변경하지 않습니다.

## 개인 성장 기능 1차
- `/내정보`, `/내순위`, `/내소통`, `/내기록`, `/레벨`, `/레벨순위` 일반 사용자 명령어.
- 기존 본방 유효 채팅 영구 집계 `user_message_stats`를 EXP 원본으로 사용. 별도 지급이나 초기화 없음. 다음 레벨 필요 EXP = round(15L + 100 ln L).
- 일일 소통 보고서는 본방 유효 채팅 기준, 현재 닉네임의 소통 기준, 설정 시간대 자정까지 남은 시간. 기존 관리자 소통미달 명령은 방별 전체 메시지를 집계하므로 결과가 다를 수 있음.
- 웹 사용자 상세에 인증된 경험치 조회 추가. 기존 관리 콘솔은 유지.
- 과거 레벨 달성 날짜는 일별 집계 합계와 누적 합계가 일치할 때만 일별 기록으로 재구성.
- 실제 PostgreSQL/LINE 배포 통합 테스트, 웹 관리 쓰기 기능, 백업 및 전체 구조 개편은 후속 작업.

## 개인 기능 Phase 2
- 개인 이미지 카드, 활동 캘린더, 월별 그래프, 주변 레벨 순위 개선.
- `/내소통`은 관리자 소통미달과 동일한 전체 메시지 기준을 본방에 적용한다. 경험치는 기존 유효 채팅 기준을 유지한다. 최근 7일 그래프는 유효 채팅으로 명시한다.
- 웹 관리자 토큰 인증 기반 레벨 순위 50명 조회 및 밝은 테마. 웹 직접 관리 기능은 아직 제공하지 않는다.
- PostgreSQL 클라이언트가 설치된 안전한 관리자 환경에서 `scripts/backup_db.sh backup.dump` 실행 가능. DATABASE_URL 필요. 별도 테스트 DB에 `pg_restore --exit-on-error --no-owner --no-privileges --dbname="$TEST_DATABASE_URL" backup.dump`로 복구 검증할 것. 운영 DB에 직접 복구하지 말 것. 자동 백업 스케줄은 미설정.
- 기존 누적 통계는 본방 변경 전후 기록을 이어서 집계한다. 소통량은 현재 본방의 상세 기록을 사용한다.

### Phase 3
- 웹 관리자 토큰으로 본방 경고 부여/최근 경고 취소 가능. 사유 필수, 웹 변경은 admin_audit에 동일 트랜잭션으로 저장. 공유 토큰이므로 개인 관리자 식별은 불가. LINE 경고 기록은 기존 테이블에 유지.
- admin_audit 테이블은 시작 시 자동 생성. 기존 데이터 삭제 없음.
- 프로필/그룹 이름 조회에만 일시적 HTTP 오류 재시도 적용. 메시지 발송은 중복 방지를 위해 재시도하지 않음.
- 복구 연습: 별도의 빈 PostgreSQL DB에 RESTORE_DATABASE_URL을 지정한 뒤 `scripts/restore_db.sh backup.dump --confirm-empty-target`. 운영 DB에 실행하지 말 것. URL 문자열 비교는 동일 DB를 완전히 식별하지 못하므로 대상 직접 확인 필수.
- LINE 명령어 변경 없음. 실제 PostgreSQL/LINE/브라우저 통합 검증은 별도 필요.

## Phase 4 운영 안정성
- DB 초기 스키마를 버전 1로 등록합니다. 기존 DB에도 동일한 멱등 DDL을 트랜잭션 및 advisory lock 아래 적용합니다. 이후 스키마 변경은 별도 버전으로 추가해야 합니다.
- 관리자 웹 시스템 메뉴에서 프로세스별 요청 수, 5xx 수, 평균 응답 시간, 정리 작업 상태, DB 버전을 확인합니다. 재시작하면 메모리 지표는 초기화됩니다.
- 예약 백업은 외부 스케줄러에서 `BACKUP_DIR=/persistent/private/backups bash scripts/scheduled_backup.sh`를 하루 한 번 실행하도록 설정합니다. DATABASE_URL, pg_dump, pg_restore, flock 및 영구 저장소가 필요합니다. Render 임시 디스크는 백업 보관용으로 사용하지 마세요. 자동 삭제는 하지 않습니다. 실제 예약 등록은 별도입니다.
- 기존 LINE 명령어 및 경험치 정책은 변경하지 않았습니다.

### Phase 5
- HTTP 5xx 및 예약 정리 실패 시 설정된 관리자방에 일반 오류 알림을 전송합니다. 프로세스별 15분 제한, 요청 내용 및 예외 상세 미전송. DB 장애 시 알림 자체가 실패할 수 있습니다.
- 개인 명령어 응답 처리 모듈 분리, 분석/개인 보고서 공통 구분선 및 진행 바 유틸리티 도입. 기존 명령어 및 도움말 변경 없음.
- 전체 명령어 레지스트리, 전체 웹훅 분리, 실제 PostgreSQL 및 LINE 검증은 아직 남아 있습니다.

## Phase 6 — 안정화 1차
- 스키마 버전 2: LINE 메시지 ID 전용 중복 방지 테이블을 추가하고 남아 있는 메시지 기록에서 ID를 소급 등록합니다. 기존 집계는 수정하지 않습니다.
- 이벤트 ID와 메시지 ID는 상세 메시지 보존 기간과 별개로 유지합니다. 이미 삭제된 과거 ID는 복원할 수 없으며 식별자 저장 공간은 계속 증가합니다.
- 메시지 ID 선점과 기존 이벤트 선점, 통계 갱신은 같은 트랜잭션에서 처리합니다. 명령 실행 및 외부 LINE 응답까지 원자적으로 보장하는 것은 아닙니다.
- 관리자 토큰 비교를 공통화하고 비 ASCII 입력으로 인한 비교 오류를 방지합니다.
- 배포 전 DB 백업 권장. 실제 PostgreSQL에서 마이그레이션 및 동시성 검증 필요. 기존 환경변수 및 명령어 변경 없음.

### Phase 7A — command metadata and permission consistency
- Shared registry owns exact aliases, settings aliases, help entries, public/delegated/admin classification and hidden commands. Argument regex parsing and handler dispatch remain in their existing modules.
- Command execution checks and help use the same permission predicate. Existing nickname role identification and keyword setup session gate are deliberately unchanged.
- Role permission updates lock the metadata row inside a transaction to avoid lost updates. No schema or environment changes.
- Unit tests and compilation passed; real PostgreSQL concurrency and LINE integration not verified. Webhook and image engine refactoring remain pending.

### Phase 7B — argument registry
Ordered compiled argument rules, head aliases, whitespace normalization and analysis periods are centralized in command_registry.py. ParsedCommand retains its existing interface. Handler dispatch in main.py remains unchanged; this is not full handler integration. Nickname authentication and keyword setup session behavior are unchanged. No schema or environment changes. Unit tests only; live LINE/PostgreSQL not verified.

### Phase 7C — central execution gate
All registered command keys map to execution routes. The callback checks the shared permission policy once before entering a route, preserving existing denial messages. Keyword setup session checks and nickname-based role identification remain unchanged by request. Actual command bodies remain in main.py; function extraction is a subsequent refactor. No schema or deployment changes. Tests cover route completeness and the permission matrix, not live LINE/PostgreSQL behavior.

### Phase 7D — 웹훅 처리 분리

- `main.py`는 FastAPI 초기화, 수명주기, 운영 API를 유지하고 `/callback` 라우터를 등록한다.
- `linebot_app/webhook.py`: 기존 서명 검증과 이벤트 순서, 그룹 참여 시 이름 갱신을 유지하며 메시지/입퇴장 이벤트를 전달한다.
- `linebot_app/membership_handler.py`: 기존 입퇴장 기록 및 환영 메시지 처리.
- `linebot_app/message_handler.py`: 메시지 저장, 권한 판정, 키워드 세션, 명령 실행 및 공통 답장. `execute_command`를 별도 함수로 추출하고 직접 응답 여부 및 멘션 claim을 반환한다. 운영 중 변경되는 역할/소통 설정은 초기화와 실행이 같은 모듈 전역 상태를 사용하도록 유지했다.
- 사용하지 않던 main의 LINE Configuration 객체와 중복 관리자 판정 지역 변수를 제거했다. 기존 Flex 모듈은 이미지 보고서의 대체 경로에서 참조하므로 삭제하지 않았다.
- 명령어/권한 정책, 도움말, DB 스키마, 환경변수, 이미지 디자인은 변경하지 않았다. 닉네임 인증 및 키워드 세션 권한 동작도 그대로 유지한다.
- 단위 테스트 54개 통과. 신규 웹훅 테스트는 AST로 추출한 실제 함수에 모의 의존성을 주입해 이벤트 순서, 서명 누락, 중복 메시지 조기 종료를 확인한다. 현재 환경에 LINE SDK와 asyncpg가 없어 실제 모듈 import 및 서버/DB 통합 테스트는 하지 못했다. 개별 명령 핸들러 및 공통 이미지 엔진 추가 분리는 후속 작업이다.

## Phase 7E — 파일 구조 및 이미지 렌더링 통합
- `render_engine.py`: 폰트 탐색, grapheme/emoji 처리, 카드 배경, 구분선, 진행률, 히트맵 색상, PNG 인코딩, 분석/개인 레이아웃을 통합. 기존 레이아웃별 색상과 좌표 유지.
- `image_reports.py`: 기존 이미지 전송 및 텍스트 대체 경로 유지. 이전 Flex payload 생성기는 내부 fallback 함수로 이동(실제 Flex 발송은 하지 않음).
- 명령어 파싱 및 도움말을 `command_registry.py`, 토큰 검사를 `permissions.py`, 읽기 재시도를 `line_client.py`, 개인 응답을 `personal.py`, 오류 알림을 `monitoring.py`에 통합. 사용자 검색/방 이름/웹 경고는 `services.py`, 유효 메시지 필터는 `line_utils.py`로 이동.
- 테스트는 6개 파일로 통합; `python -m unittest discover -s tests -v` 실행. 8개 PNG 레이아웃 샘플의 Phase 7D 대비 SHA-256 일치 확인(동일 로컬 폰트 환경). 실제 LINE/DB 연결 테스트는 별도 필요.
- 백업 스크립트 3개와 Dockerfile은 기존 외부 호출 및 배포 호환성을 위해 유지. 분석 지표 모듈도 독립적인 순수 함수 테스트를 위해 유지. 기존 문서의 과거 파일 경로는 이전 버전 설명이며 현재 경로는 위 내용 참조.
- 닉네임 기반 관리자 인증, 키워드 세션 권한, 경험치, DB 스키마, 명령어 및 도움말 내용 변경 없음.

### Phase 7F — 안정화 1차
- LINE/웹 경고 취소의 SQL을 공통 원자적 UPDATE로 통합. 이미 취소된 경고를 성공으로 보고하지 않도록 RETURNING 결과 사용.
- FastAPI lifespan에 AsyncExitStack 적용: 시작 실패 또는 종료 중 개별 정리 실패 시에도 등록된 나머지 자원 정리 시도.
- DB 초기화 취소 시에도 풀 정리 시도.
- 경고 취소 SQL 및 잘못된 웹훅 서명 회귀 테스트 추가. 기존 명령어/도움말/권한/이미지 디자인 유지.
- 실제 LINE SDK 및 PostgreSQL 서버가 없는 환경에서 단위 테스트만 실행. 실제 동시성, 배포 및 외부 API 통합 검증은 남아 있음. 메시지 저장 이후 명령 실행 실패 시 재전송으로 명령이 복구되지 않는 기존 한계도 남아 있음.

### Phase 7G
- Extracted all 21 execution routes into independent async functions in message_handler.py; dispatch uses COMMAND_HANDLERS after existing authorization. Shared mutable settings remain in the same module. No command/help changes or new modules.
- Updated route coverage test and added mocked dispatch/room-setting tests. Live LINE/PostgreSQL integration remains unverified.

### Phase 7H — CommandContext
- All 21 command handlers and execute_command now accept one keyword-constructed, frozen/slotted per-message context. ParsedCommand is the sole source of parsed arguments. The reply list remains shared and mention claims retain their existing return contract.
- No public command, help, schema, authentication, or keyword-session policy changes. No new project files.
- 60 unit tests passed locally; live LINE/PostgreSQL integration remains unverified.

### Phase 7H fix
Automatic usage hints now require an exact visible command head; numeric slash commands are ignored. Explicit help is unchanged.

### Phase 7I — common message response delivery
- CommandResult now carries prepared LINE messages and mention claims; command handlers no longer call reply_message directly.
- send_response centralizes message-event replies, text joining/truncation, five-message limit, and mention delivery acknowledgement. Keyword setup and reactions use the same boundary.
- Existing report generation failure logging and report send error suppression retained; personal and keyword send errors propagate as before. Membership greetings and scheduled push messages remain separate.
- Existing numeric command help fix and permission policies unchanged. 65 unit tests passed; live LINE/PostgreSQL not verified.

### 본방 소통미달
- `/소통미달` 및 날짜 인수 조회는 호출 방 대신 설정된 본방의 전체 메시지와 기존 참여자 기준을 사용한다. 본방 미설정 시 설정 안내를 반환한다. 닉네임 조회도 본방 기준으로 수행한다.

### 본방 소통미달 참여자 필터
오늘은 LINE 멤버 목록 우선, 조회 불가 시 입퇴장 및 채팅 기록 기준. 과거는 해당 날짜 종료 시점 기준으로 추정. 기존 기록 유지.

### 소통미달 현재 참여 확인
전체 멤버 API 실패 시 캐시 닉네임 대신 본방 멤버 프로필을 직접 확인하며 404는 제외한다. 기록 기준 안내 문구 제거. 과거 날짜 집계 정책 유지.

### 관리자 사용자 편집 및 현재 참여자 통계
- DB migration 3: 관리자 표시 이름/메모, 경험치 보정값, 수정 감사 기록. 기존 원본 메시지는 변경하지 않는다.
- 채팅 수 변경 시 경험치를 보존하고, 경험치/레벨 변경 시 채팅 수를 보존한다. 날짜별 수정은 누적 채팅 수에도 차이를 반영한다. 누적 직접 수정은 날짜별 기록을 재분배하지 않는다.
- 현재 참여자 통계는 LINE 멤버 목록 또는 개별 프로필 검증을 사용한다. API 오류 시 검증되지 않은 과거 기록을 현재 멤버로 간주하지 않는다.
- 관리자 편집은 절대값 설정 방식이며 운영 DB 백업 후 배포 권장. 실제 PostgreSQL/LINE 및 브라우저 테스트 필요.

## Ranking-only membership filter
Totals, activity counts, trends and concentration retain departed users. Only ranking rows are filtered. Expected LINE listing 403 is cached per API client until restart; individual profile fallback remains unchanged.

### 관리자 콘솔 UI 리뉴얼
- 로그인과 작업 화면 분리, 6개 메뉴별 화면 전환, 메뉴 진입 시 필요한 API만 조회.
- 사용자 목록과 상세 패널 분리, 주요 수치에서 바로 수정, 모바일 대응.
- 기존 API, 권한, 통계, DB 스키마 유지. 운영 연동 검증은 별도 필요.

### 콘텐츠 2차 개선
- 성장 그래프에 관리자 XP/레벨 변경 이력과 최근 7일 평균 기반 예상 기간 반영. 누락된 과거 기록은 현재 XP에 맞춰 추정하므로 실제 과거 XP와 다를 수 있음.
- 키워드 상위 단어 시각화 및 선택적 Kiwi 형태소 분석. 호환 환경에서 `pip install kiwipiepy` 설치 시 사용, 미설치 시 기존 정규식 사용.
- 관리자 활동 분석 화면에서 주인공 및 최근 7일 키워드 조회.
- 자정 확정 저장은 미구현.

### 콘텐츠 V3
- 마이그레이션 4: 완료된 날짜의 주인공 순위를 트랜잭션으로 저장. 30초마다 확인하며 재시작 시 누락 날짜를 보충한다. 과거 데이터는 최초 실행 시 현재 저장된 일별 통계로 확정한다. 공동 1위 포함, 확정 이후 수정은 반영하지 않는다. 지연 도착 메시지는 확정 이후 반영되지 않는다.
- 키워드 테스트의 DB 의존성 지연 로딩, PNG 렌더링 및 확정 SQL 호출 단위 테스트 추가. 실제 PostgreSQL 연동 미검증.

### 이전 /키워드 비활성화 이력
- 이후 /키워드 설정과 사용자별 등록 세션을 다시 활성화했습니다. /키워드분석은 별도 기능입니다.

### Keyword quality update
Keyword rankings use distinct message counts, distinct author counts and previous-period inverse frequency. Kiwi remains optional; fallback strips common Korean endings heuristically. Analysis runs off the event loop. Install kiwipiepy separately if a compatible wheel is available; fallback is not full morphological analysis. No schema changes.


### 본방 경고 및 소통미달 현재 참여자 통합
- LINE 경고 부여, 취소, 현황, 경고주의는 실행 방에 관계없이 설정된 본방의 경고만 사용한다. 웹 관리자 경고와 같은 저장 범위를 사용하며 기존 권한, 검색 번호, 경고 기록은 유지한다. 이전에 본방 외 방에 저장된 경고는 자동 이동하지 않는다.
- 소통미달은 오늘뿐 아니라 과거 날짜 조회에도 현재 본방 멤버 필터를 적용한다. 과거 조회는 해당 날짜 종료 시점에 참여한 것으로 확인되는 현재 멤버만 대상으로 한다. 멤버 목록 API가 제한되면 최신 입퇴장/채팅 기록으로 후보를 좁힌 뒤 본방 프로필을 직접 검증한다. 404는 제외하며 캐시 닉네임으로 참여 여부를 판정하지 않는다. 확인할 수 없는 무채팅 멤버와 오래된 참여 기록은 API/기록 제한으로 누락될 수 있다.
- 누적 채팅, 경험치, 통계, 과거 경고 기록 및 DB 스키마는 변경하지 않는다.

### 닉네임 생성
- `/닉 남자 준이 09 바닐라` → `🎢준이⁰⁹_𝓥` (역할 아이콘 미설정 시)
- 성별은 남자·여자, 숫자는 두 자리, 성향은 돔·스위치·섭·바닐라를 입력합니다.
- `/역할설정 남자노미클 이모티콘`, `/역할설정 여자 이모티콘`에 저장된 값을 우선 사용합니다. 미설정 기본값은 각각 🎢, 👩입니다.
- 생성 결과는 복사용 텍스트입니다. LINE 프로필이나 관리자 권한은 변경하지 않습니다.


### 쿨타임과 검색 도움말
- 일반 멤버는 개인 조회 명령별 쿨타임이 적용됩니다. 관리자(기존 방장·관리자 권한)는 면제됩니다. 사용자별로 방을 옮겨도 제한이 유지됩니다.
- `/쿨타임설정`으로 확인하고 `/쿨타임설정 내정보 60`으로 분 단위 변경, `/쿨타임설정 내정보 해제`로 해제합니다. 제한 시간 변경은 기존 마지막 사용 시각에도 적용됩니다.
- `/유저 준이`, `/통계 준이`, `/닉변 준이`, `/입퇴장 준이`, `/경고 조회 준이`는 기존 권한으로 조회합니다. 동명이인은 검색 번호로 선택합니다.
- `/선택 2` 후 `/유저 선택` 등으로 검색 대상을 재사용할 수 있습니다. `/검색 최근`과 선택은 원래 검색의 5분 만료 시간을 연장하지 않습니다.
- 경고에는 닉네임, 태그 또는 검색 번호를 사용할 수 있습니다. `/닉`은 기본 관리자 전용이며 권한 설정으로 허용할 수 있습니다.
- 도움말은 `/도움말`에서 카테고리를 선택하거나 `/도움말 검색 통계`로 검색합니다.

### 경고 검색 및 태그
- 경고 권한이 있는 역할은 /경고 검색 준이 또는 /검색 준이로 검색할 수 있습니다.
- /경고 1, /경고 취소 1, /경고 조회 1로 검색 결과를 사용합니다.
- /경고 @사용자, /경고 취소 @사용자, /경고 조회 @사용자를 지원합니다.
- /선택 1 후 /경고 선택으로 대상을 재사용할 수 있습니다. 검색 결과는 5분간 유지됩니다.

### 경고 닉네임 처리
- /경고 닉네임과 /경고 취소 닉네임은 검색 결과가 한 명이면 즉시 부여·취소합니다.
- 동명이인 또는 여러 검색 결과가 있으면 번호 목록을 표시합니다. /경고 1 또는 /경고 취소 1로 처리합니다.
- /경고 검색 닉네임은 변경 없이 검색만 합니다. 검색 결과는 5분간 유지됩니다.

### 경고 개수와 사유
- /경고 준이 2 반복 도배 — 경고 2개 부여, 사유 저장
- /경고 취소 준이 2 오인 처리 — 최근 경고 2개 취소, 취소 사유 저장
- /경고 준이 사유 반복 도배 — 경고 1개 부여
- /경고 @사용자 2 반복 도배 또는 /경고 1 2 반복 도배도 지원합니다.
- 개수는 1~100개, 사유는 최대 500자입니다. 생략하면 기존처럼 1개를 처리합니다.
- 동명이인은 번호를 선택하고 개수와 사유를 다시 입력합니다. /경고 취소 1 2 오인 처리
- /경고 조회 준이에서 최근 유효 경고 10개의 사유를 볼 수 있습니다.
- 요청한 취소 개수가 부족하면 아무 경고도 취소하지 않습니다.
- 관리자 대시보드에서도 개수와 사유를 입력할 수 있습니다. 기존 경고는 사유 미기록으로 표시됩니다.

### 도움말 유지 관리
명령어를 추가·변경·삭제할 때 command_registry.py의 명령 등록, 권한, SECTIONS와 HELP_TOPICS를 함께 갱신합니다. /도움말 목록과 /도움말 명령이름의 예시, 검색·태그·번호·쿨타임 사용법을 확인하고 도움말 테스트를 실행합니다.

### 인증자와 명령어 권한
- /역할설정 인증자 🔖 로 인증자 직급의 닉네임 이모티콘을 설정합니다. 초기화는 /역할설정 인증자 초기화입니다.
- /권한설정 역할 인증자 경고 허용
- /권한설정 개인 @사용자 내정보 차단
- /권한설정 개인 @사용자 내정보 기본
- /권한설정 역할 인증자 또는 /권한설정 개인 @사용자로 별도 설정을 조회합니다.
- /권한설정 목록에서 설정 가능한 명령어를 확인합니다. 개인 예외가 직급보다 우선하고, 여러 직급의 충돌은 차단이 우선합니다. 기본은 별도 예외를 삭제합니다. 기존 직급 권한이 있으면 기본값에 적용됩니다.
- 관리자 기본 명령은 /권한설정으로 허용할 수 있습니다. /권한설정은 방장·부방장·관리자 및 ADMIN_USER_IDS만 사용할 수 있습니다. 방장·관리자 및 ADMIN_USER_IDS는 기존처럼 명령어 제한에서 제외됩니다.
- /키워드 설정 안녕 2 후 텍스트·사진·LINE 스티커를 두 번 보내면 모든 방에 등록합니다. /키워드 목록, /키워드 삭제 안녕, /키워드 취소를 지원합니다.
- 설정은 같은 방과 사용자에 한정되며 15분 후 만료됩니다. 사진 응답은 공개 HTTPS 주소 설정이 필요합니다. /키워드분석은 별도 기능입니다.

### 전체 방 키워드
- /키워드 설정으로 등록한 응답은 봇이 참여한 모든 방에서 동작합니다.
- 기존 방별 등록도 전체 방에 적용합니다. 같은 키워드는 새 전체 등록을 우선하고, 기존 등록끼리는 최근 수정한 것을 사용합니다.
- /키워드 목록은 전체 키워드를 표시합니다. /키워드 삭제는 해당 키워드의 기존 방별 등록까지 모두 삭제합니다.
- 등록 중인 메시지는 설정을 시작한 방과 사용자에 한정합니다.

## 관리자 채팅 기록과 이미지

- 대시보드의 사용자 관리에서 사용자를 선택하면 전체 대화방 또는 본방의 보존된 채팅을 조회할 수 있습니다. 이전 기록은 30개씩 불러옵니다.
- 수신한 이미지 원본은 LINE 콘텐츠 API에서 백그라운드로 가져와 PostgreSQL에 저장합니다. JPEG, PNG, GIF, WebP, BMP, TIFF, AVIF, HEIC, HEIF를 최대 20 MiB까지 저장합니다. 4개 작업자가 새 메시지 저장 직후 대기열을 처리하며 일시적인 실패는 최대 5회 시도합니다. LINE이 실제로 제공하는 형식만 저장할 수 있습니다.
- 이미지 열람 API는 기존 관리자 토큰이 필요합니다. 기존 이미지의 LINE 메시지 ID가 남아 있으면 저장을 시도합니다. LINE에서 이미 삭제했거나 접근할 수 없는 이미지는 복구할 수 없습니다.
- 상세 채팅과 이미지에는 기존 RETENTION_DAYS 보존 정책이 적용됩니다. 정리 시 메시지와 연결된 이미지도 삭제됩니다. 이미지 저장으로 DB 용량이 늘어나므로 저장 공간과 백업 정책을 확인하세요.

## 삭제된 채팅 기록

- LINE 전송 취소 이벤트를 받으면 사용자별 채팅 기록의 ‘삭제된 기록’에 별도로 표시합니다. 일반 기록에서는 제외합니다.
- 전송 취소 시각을 표시합니다. 삭제 전에 저장된 이미지도 관리자 인증 후 볼 수 있습니다. 이미지는 LINE에서 다운로드할 수 있을 때만 저장됩니다.
- 이전 버전에서 놓친 전송 취소 이벤트는 소급 확인할 수 없습니다. 보존 기간이 지나면 삭제된 기록과 이미지도 정리됩니다.
- 키워드 분석에서 전송 취소된 메시지를 제외하도록 인덱스를 다시 구축합니다. 이미 집계된 누적 채팅 수와 경험치는 유지합니다.
- LINE은 전송 취소된 메시지를 열람하거나 사용하지 못하도록 삭제할 것을 권장합니다. 이 기능은 별도 관리자 열람을 위해 내용을 보존하므로 운영 전 이용자 고지 및 개인정보 보존 정책을 검토하세요.

## React 관리자 대시보드

- 화면 소스는 `dashboard-ui/src/`에 있습니다. 화면별 컴포넌트, API 요청, 데이터 조회 훅, 공통 UI를 분리했습니다.
- 운영 현황, 사용자 관리, 일반·삭제 채팅과 이미지, 활동 분석·키워드 설정, 레벨 순위, 경고 이력, 시스템 설정을 지원합니다.
- 관리자 토큰은 페이지 메모리에만 보관합니다. 기존 API 인증과 데이터베이스 구조를 그대로 사용합니다.
- Docker는 Node 빌드 단계에서 프런트엔드를 빌드합니다. Python만 배포할 때는 포함된 `linebot_app/web/dist/`를 함께 배포하세요.

### 화면 개발

Node.js 22.12 이상에서 다음 명령을 실행하세요.

```bash
cd dashboard-ui
npm ci
npm run dev
```

개발 서버는 8000번 포트의 FastAPI로 API 요청을 전달합니다. 배포용 파일을 갱신하려면 `npm run build`를 실행하고 생성된 `linebot_app/web/dist/`를 포함하세요.

브라우저 점검은 빌드 후 `npx playwright-core install chromium`과 `npm run test:ui`로 실행합니다. 설치된 Chromium을 쓸 경우 `CHROMIUM_PATH`에 실행 파일 경로를 지정할 수 있습니다. 점검은 모의 API를 사용합니다.


대시보드 운영 기능과 테스트 방법은 [DASHBOARD_OPERATIONS.md](DASHBOARD_OPERATIONS.md)를 참고하세요.

- 수신 음성 메시지도 백그라운드에서 최대 50 MiB까지 저장합니다. 관리자 대시보드의 채팅 기록에서 음성을 재생·다운로드할 수 있습니다. 최근 24시간의 기존 음성은 배포 시 저장을 시도합니다.
