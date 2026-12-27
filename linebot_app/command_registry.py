"""Shared command metadata; argument parsing remains in commands.py."""

from dataclasses import dataclass
import re


COMMANDS = {'/내정보':'개인 프로필 및 활동 캘린더','/내순위':'내 채팅 및 레벨 순위','/내소통':'일일 전체 메시지 소통량과 마감 시간','/내기록':'개인 활동 최고 기록','/레벨':'레벨과 경험치','/레벨순위':'누적 경험치 순위'}



COMMANDS.update({"/성장":"성장 그래프 (7, 90, 전체)","/키워드분석":"키워드 분석 (어제, 7, 30) · 집계 중에는 중간 결과 표시"})

COMMAND_ALIASES = {
    "/닉": "nickname_generate",
    "/쿨타임설정": "cooldown_settings",
    "/선택": "search_select",
    "/도움말": "help",
    "/도움": "help",
    "/help": "help",
    "/통계": "stats",
    "/stats": "stats",
    "/통계 대화방": "stats group",
    "/stats group": "stats group",
    "/통계 나": "stats me",
    "/stats me": "stats me",
    "/통계 전체": "stats all",
    "/stats all": "stats all",
    "/멘션": "mentions",
    "/mentions": "mentions",
    "/데이터베이스": "db",
    "/db": "db",
    "/경고": "warnings",
    "/경고주의": "warning_alerts",
    "/소통미달": "low_activity",
    "/소통설정": "activity_settings",
    "/역할설정": "role_settings",
    "/권한설정": "permission_settings",
    "/입퇴장": "membership",
    "/환영설정": "welcome_settings",
    "/본방설정": "main_room_settings",
}


SETTINGS_ALIASES = {"본방": "/본방설정", "관리자방": "/관리자방설정", "주간보고": "/분석 설정", "환영": "/환영설정", "역할": "/역할설정", "권한": "/권한설정", "소통": "/소통설정"}


SECTIONS = {
    "개인": [("personal", f"{cmd} — {desc}") for cmd,desc in COMMANDS.items()],
    '통계': [('stats me','/통계 나 — 내 채팅 통계'), ('stats','/통계 — 본방 누적 통계 (순위는 현재 참여자)'), ('stats user','/통계 @사용자 또는 /통계 번호 — 개인 통계'), ('stats day','/통계 -7 — 7일 전 통계 (최대 365일)'), ('stats all','/통계 전체 — 본방 전체 통계 (순위는 현재 참여자)'), ('stats group','/통계 대화방 — 대화방별 통계')],
    '분석': [('search_select','/선택 번호 — 최근 검색 결과 선택'), ('user_search','/검색 최근 — 최근 검색 결과 재사용'), ('user_search','/검색 닉네임 — 현재·과거 닉네임 검색 (태그 대신 번호 사용, 5분)'), ('user_report','/유저 @사용자 또는 /유저 번호 — 사용자 정보'), ('nickname_report','/닉변 @사용자 또는 /닉변 번호 — 전체 방의 닉네임 변경 15건'), ('weekly_report','/분석 — 이번 주 활동 분석'), ('weekly_report','/분석 지난주 — 지난주 활동'), ('weekly_report','/분석 이번주 — 이번 주 활동'), ('weekly_report','/분석 한달 — 최근 30일'), ('activity_report','/분석 시간대 — 최근 7일'), ('activity_report','/분석 시간대 30 — 기간 지정 (1~90일)')],
    '관리': [('warnings','/경고 @사용자 또는 /경고 번호 — 본방 경고 부여'), ('warnings','/경고 취소 @사용자 또는 /경고 취소 번호 — 본방 경고 취소'), ('warnings','/경고 — 본방 경고 현황'), ('warning_alerts','/경고주의 — 본방 경고 기준 도달 조회'), ('low_activity','/소통미달 · /소통미달 -1 — 현재 본방 참여자 소통미달 (오늘·어제)'), ('activity_settings','/설정 소통 — 소통 기준 설정'), ('membership','/입퇴장 — 본방 기록'), ('membership','/입퇴장 전체 — 전체 방 기록'), ('membership','/입퇴장 @사용자 또는 /입퇴장 번호 — 사용자별 전체 방 기록')],
    '설정': [('cooldown_settings','/쿨타임설정 — 명령어별 쿨타임 조회·변경'), ('nickname_generate','/닉 남자 준이 09 바닐라 — 닉네임 생성'), ('settings_overview','/설정 — 현재 설정'), ('main_room_settings','/설정 본방 · /설정 본방 해제'), ('admin_report_room','/설정 관리자방 · /설정 관리자방 해제'), ('weekly_report','/설정 주간보고 켜기 · /설정 주간보고 끄기'), ('role_settings','/설정 역할 — 역할 이모티콘'), ('permission_settings','/설정 권한 — 직급별 권한'), ('welcome_settings','/설정 환영 — 현재 방 환영 메시지'), ('welcome_settings','/설정 환영 문구 {이름}님, 환영합니다!'), ('welcome_settings','/설정 환영 켜기 · /설정 환영 끄기 · /설정 환영 초기화')],
}

# Keep category entries and permission keys shared with the command registry.
_lookup_keys = {"user_search", "search_select", "user_report", "nickname_report"}
SECTIONS["조회"] = [entry for entry in SECTIONS["분석"] if entry[0] in _lookup_keys]
SECTIONS["분석"] = [entry for entry in SECTIONS["분석"] if entry[0] not in _lookup_keys]
SECTIONS["조회"].extend([
    ("user_report", "/유저 닉네임 또는 /유저 선택 — 사용자 정보"),
    ("nickname_report", "/닉변 닉네임 또는 /닉변 선택 — 닉네임 변경 이력"),
])
SECTIONS["통계"].append(("stats user", "/통계 닉네임 또는 /통계 선택 — 개인 통계"))
SECTIONS["관리"].extend([
    ("membership", "/입퇴장 닉네임 또는 /입퇴장 선택 — 사용자 입퇴장"),
    ("warnings", "/경고 조회 닉네임 또는 /경고 조회 번호 — 경고 횟수 조회"),
    ("warnings", "/경고 닉네임 또는 /경고 취소 닉네임 — 고유 대상 즉시 부여·취소, 동명이인은 번호 선택"),
    ("warnings", "/경고 검색 닉네임 — 경고 권한으로 대상 검색"),
    ("warnings", "/경고 닉네임 | 2 | 사유 · /경고 취소 1 | 2 | 사유 — 개수·사유 지정"),
])

DELEGATION_NAMES = {"경고": "warnings", "경고주의": "warning_alerts", "소통미달": "low_activity", "소통설정": "activity_settings", "입퇴장": "membership", "데이터베이스": "db"}
DELEGABLE = frozenset(DELEGATION_NAMES.values())
PUBLIC = frozenset({"help", "personal", "stats me", "mentions"})
HIDDEN = frozenset({"mentions", "db"})

# Command-specific help follows the execution permission keys.
HELP_TOPICS = {
    "경고": ("warnings", (
        "/경고 — 본방 경고 현황",
        "/경고 준이 — 대상이 한 명이면 경고 1개 부여",
        "/경고 준이 | 2 | 반복 도배 — 경고 2개와 사유 저장",
        "/경고 취소 준이 | 2 | 오인 처리 — 최근 경고 2개 취소",
        "/경고 조회 준이 — 경고 개수와 최근 사유 조회",
        "/경고 검색 준이 — 변경 없이 대상 검색",
        "태그도 사용할 수 있어요. 동명이인이면 /경고 1 또는 /경고 취소 1로 선택하고 개수·사유를 다시 입력하세요.",
        "검색 번호는 5분간 유지돼요. 개수는 1~100개, 사유는 최대 500자예요.",
        "취소할 경고가 요청 개수보다 적으면 아무것도 취소하지 않아요.",
    )),
    "검색": ("user_search", (
        "/검색 준이 — 현재·과거 닉네임 검색",
        "/검색 최근 — 최근 검색 결과 조회",
        "/선택 1 — 검색 대상 선택",
        "/유저 1 · /통계 1 · /경고 1 — 번호로 대상 지정",
        "검색 결과는 5분간 유지돼요. 각 명령어의 사용 권한이 필요해요.",
    )),
    "닉": ("nickname_generate", (
        "/닉 남자 준이 09 바닐라 — 복사용 닉네임 생성",
        "성별은 남자·여자, 숫자는 두 자리, 성향은 돔·스위치·섭·바닐라예요.",
        "관리자 전용이에요. LINE 프로필은 직접 변경해야 해요.",
    )),
    "쿨타임설정": ("cooldown_settings", (
        "/쿨타임설정 — 현재 제한 시간 조회",
        "/쿨타임설정 내정보 60 — 60분으로 변경",
        "/쿨타임설정 내정보 해제 — 제한 해제",
        "명령어별로 분 단위 설정이 가능해요. 관리자에게는 쿨타임이 적용되지 않아요.",
    )),
}

@dataclass(frozen=True, slots=True)
class CommandSpec:
    key: str
    aliases: tuple[str, ...]
    permission: str
    hidden: bool

_KEYS = set(COMMAND_ALIASES.values()) | {key for entries in SECTIONS.values() for key, _ in entries}
REGISTRY = {key: CommandSpec(key, tuple(alias for alias, target in COMMAND_ALIASES.items() if target == key), "public" if key in PUBLIC else "delegated" if key in DELEGABLE else "admin", key in HIDDEN) for key in _KEYS}

def allowed(key, *, admin=False, granted=()):
    spec = REGISTRY.get(key)
    if key in {"user_search", "search_select"} and ({"warnings", "membership"} & set(granted)):
        return True
    return bool(spec and (spec.permission == "public" or admin or (spec.permission == "delegated" and key in granted)))


# Ordered argument rules preserve the legacy parser's exact matching semantics.
# Each rule supplies a command key and optionally a ParsedCommand field.
ARGUMENT_RULES = (
    ("help", r"/도움말(?:\s+.+)?", None, False),
    ("settings_overview", r"/설정(?:\s+.+)?", None, False),
    ("stats day", r"/통계\s+-(\d+)", "stats_day_offset", True),
    ("stats user", r"/통계\s+(?:@.+|[0-9]+)", None, False),
    ("warnings", r"/경고(?:\s[\s\S]*|$)", None, False),
    ("low_activity", r"/소통미달(?:\s+-(\d+))?", "low_activity_offset", True),
    ("membership", r"/입퇴장(?:\s+(.+))?", None, False),
    ("activity_settings", r"/소통설정(?:\s+(.+))?", "activity_settings_argument", False),
    ("role_settings", r"/역할설정(?:\s+(.+))?", "role_settings_argument", False),
    ("permission_settings", r"/권한설정(?:\s+(.+))?", "permission_settings_argument", False),
    ("welcome_settings", r"/환영설정(?:[ \t]+([\s\S]*))?", "welcome_settings_argument", False),
    ("main_room_settings", r"/본방설정(?:[ \t]+(.+))?", "main_room_settings_argument", False),
    ("nickname_generate", r"/닉(?:\s+.*)?", None, False),
    ("cooldown_settings", r"/쿨타임설정(?:\s+.*)?", None, False),
    ("search_select", r"/선택(?:\s+.*)?", None, False),
    ("user_search", r"/검색(?:\s+.+)?", None, False),
    ("user_report", r"/유저(?:\s+.+)?", None, False),
    ("nickname_report", r"/닉변(?:\s+.+)?", None, False),
    ("activity_report", r"/분석\s+시간대(?:\s+.*)?", None, False),
    ("weekly_report", r"/(?:분석|주간보고)(?:\s+.*)?", None, False),
    ("admin_report_room", r"/관리자방설정(?:\s+.*)?", None, False),
)
COMPILED_RULES = tuple((key, re.compile(pattern), field, numeric) for key, pattern, field, numeric in ARGUMENT_RULES)
HEAD_ALIASES = {"/help": "/도움말", "/도움": "/도움말"}
COLLAPSE_WHITESPACE = frozenset({"/키워드분석", "/닉", "/쿨타임설정", "/선택", "/분석", "/주간보고", "/관리자방설정", "/본방설정", "/도움말", "/통계", "/stats", "/소통미달"})
PERIOD_ALIASES = {"이번 주": "이번주", "지난 주": "지난주", "한 달": "한달"}
ANALYSIS_PERIODS = {"/분석": "current", "/분석 이번주": "current", "/분석 지난주": "last", "/주간보고": "last", "/분석 한달": "month"}


# Execution routes share the same permission policy as help.
EXECUTION_ROUTES = {'nickname_generate':'nickname_generate','cooldown_settings':'cooldown_settings','search_select':'search_select','personal': 'personal', 'settings_overview': 'settings_overview', 'user_search': 'user_search', 'activity_report': 'reports', 'admin_report_room': 'reports', 'nickname_report': 'reports', 'user_report': 'reports', 'weekly_report': 'reports', 'main_room_settings': 'main_room_settings', 'help': 'help', 'stats user': 'stats user', 'stats': 'stats_summary', 'stats day': 'stats_summary', 'stats group': 'stats_summary', 'stats all': 'stats all', 'stats me': 'stats me', 'mentions': 'mentions', 'welcome_settings': 'welcome_settings', 'role_settings': 'role_settings', 'permission_settings': 'permission_settings', 'activity_settings': 'activity_settings', 'low_activity': 'low_activity', 'warning_alerts': 'warning_alerts', 'warnings': 'warnings', 'membership': 'membership', 'db': 'db'}
DENIAL_MESSAGES = {'settings_overview': '사용 권한이 없어요.', 'user_search': '사용 권한이 없어요.', 'activity_report': '사용 권한이 없어요.', 'admin_report_room': '사용 권한이 없어요.', 'nickname_report': '사용 권한이 없어요.', 'user_report': '사용 권한이 없어요.', 'weekly_report': '사용 권한이 없어요.', 'main_room_settings': '🔒 본방 설정은 방장과 관리자만 사용할 수 있어요.', 'stats user': '사용 권한이 없어요.', 'welcome_settings': '🔒 환영 메시지 설정은 방장과 관리자만 사용할 수 있어요.', 'role_settings': '🔒 역할 이모티콘 설정은 관리자 전용이에요.', 'permission_settings': '🔒 권한 설정은 방장과 관리자만 변경할 수 있어요.', 'activity_settings': '🔒 소통 기준 설정은 관리자만 사용할 수 있어요.', 'low_activity': '🔒 소통량 관리 명령어는 관리자만 사용할 수 있어요.', 'warning_alerts': '🔒 경고 관리 명령어는 관리자만 사용할 수 있어요.', 'warnings': '🔒 경고 관리 명령어는 관리자만 사용할 수 있어요.', 'membership': '🔒 입퇴장 기록은 관리자만 조회할 수 있어요.', 'db': '사용 권한이 없어요.'}

def resolve_execution(key, *, admin=False, granted=()):
    if key is None:
        return None, None
    route = EXECUTION_ROUTES.get(key)
    if route is None or not allowed(key, admin=admin, granted=granted):
        return None, DENIAL_MESSAGES.get(key, "사용 권한이 없어요.")
    return route, None


# commands





def normalize_command(text: str) -> str:
    text = text.strip()
    if not text.startswith("/"):
        return text
    head, *tail = text.split(maxsplit=1)
    head = HEAD_ALIASES.get(head.casefold(), head)
    if head == "/설정" and tail:
        key, *arg = tail[0].split(maxsplit=1)
        if key in SETTINGS_ALIASES:
            head, tail = SETTINGS_ALIASES[key], arg
            if arg and arg[0].strip() in {"확인", "조회", "상태"}: arg = ["확인"]; tail = arg
            if arg == ["확인"] and key in {"소통", "환영", "역할", "권한"}: tail = []
            if arg == ["확인"] and key in {"본방", "주간보고"}: return "/설정 " + key + " 확인"
    # Preserve free-form welcome text, nicknames and keyword arguments.
    if head in COLLAPSE_WHITESPACE:
        tail = [" ".join(tail[0].split())] if tail else []
    if head == "/분석" and tail:
        tail[0] = PERIOD_ALIASES.get(tail[0],tail[0])
    return head + (" " + tail[0] if tail else "")


def analysis_period(text: str) -> str | None:
    return ANALYSIS_PERIODS.get(normalize_command(text))


@dataclass(frozen=True, slots=True)
class ParsedCommand:
    name: str | None
    stats_day_offset: int = 0
    low_activity_offset: int = 0
    activity_settings_argument: str = ""
    keyword_settings_argument: str = ""
    role_settings_argument: str = ""
    permission_settings_argument: str = ""
    welcome_settings_argument: str = ""
    main_room_settings_argument: str = ""


def parse_command(text: str) -> ParsedCommand:
    """Normalize a message into a command using the slash command prefix."""
    text = normalize_command(text)
    command = "personal" if text in COMMANDS or re.fullmatch(r"/성장(?: (?:[1-9][0-9]{0,2}|전체))?|/키워드분석(?: (?:어제|7|30))?", text) else COMMAND_ALIASES.get(text.casefold())
    for key, pattern, field, numeric in COMPILED_RULES:
        match = pattern.fullmatch(text)
        if match is None:
            continue
        values = {}
        if field:
            argument = match.group(1) or ""
            values[field] = int(argument or 0) if numeric else argument.strip()
        return ParsedCommand(name=key, **values)
    if command is None and re.fullmatch(r"/통계\s+[^\s]+", text):
        if text.split()[1] not in {"이번주", "한달", "시간대", "지난주", "나"}:
            command = "stats user"
    return ParsedCommand(name=command)


# help_text
command_allowed = allowed
"""Permission-aware command reference. Hidden commands are intentionally omitted."""



def build_help(activity_standard: str, *, admin=False, granted=(), section='', cooldowns=None) -> str:
    def allowed(key):
        return key not in HIDDEN and command_allowed(key, admin=admin, granted=granted)
    visible = {name: [line for key,line in entries if allowed(key)] for name,entries in SECTIONS.items()}
    visible = {name: lines for name,lines in visible.items() if lines}
    if section:
        topic = section.strip().lstrip("/")
        if topic in HELP_TOPICS:
            key, lines = HELP_TOPICS[topic]
            return "\n".join([f"{topic} 도움말", *lines]) if allowed(key) else "조회할 수 있는 도움말이 없어요."
        if section.startswith("검색 "):
            query = section.partition(" ")[2].strip().lstrip("/")
            matches = [line for entries in visible.values() for line in entries
                       if query and query.casefold() in line.casefold()]
            return "\n".join(["명령어 검색", *matches]) if matches else "일치하는 명령어가 없어요."
        if section not in visible:
            query = section.strip().lstrip('/')
            matches = [line for entries in visible.values() for line in entries if query and query.casefold() in line.casefold()]
            if matches: return '\n'.join(['명령어 검색', *matches])
            return '조회할 수 있는 도움말: ' + ', '.join(visible)
        lines = [f'{section} 도움말', *visible[section]]
        if section in ("조회", "통계", "관리"):
            lines.append("대상 입력은 해당 명령어에서 @태그, 검색 번호, 닉네임 또는 선택을 사용할 수 있어요. 경고는 닉네임이 한 명이면 바로 처리하고, 여러 명이면 번호를 선택하세요.")
        if section == "조회":
            lines.append("검색 후 /선택 번호로 대상을 고르면 /유저 선택처럼 사용할 수 있어요. 검색 결과는 5분간 유지돼요.")
        if section == "개인" and cooldowns:
            lines.append("쿨타임 · " + " / ".join(f"{key} {value/60:g}분" for key,value in cooldowns.items() if value))
        if section == '분석': lines.append('본방의 남아 있는 채팅 기록을 분석해요. 핵심 지표, 기간별 비교 그래프, 활동 순위 5명과 시간대별 활동 분포를 이미지로 제공해요.')
        if section == '관리' and allowed('low_activity'): lines.append('현재 소통 기준: ' + activity_standard)
        if section == '설정': lines.append('설정 확인: /설정 본방 확인 · /설정 관리자방 확인 · /설정 주간보고 확인 · /설정 소통 확인 · /설정 환영 확인 · /설정 역할 확인 · /설정 권한 확인\n자동 주간 보고는 본방·관리자방 지정 후 켜면 월요일에 지난주 결과를 발송해요.')
        return '\n'.join(lines)
    lines = ["📖 도움말", "카테고리를 선택해 자세한 사용법을 확인하세요."]
    for name in ("개인", "통계", "조회", "분석", "관리", "설정"):
        if name in visible:
            lines.append(f"/도움말 {name}")
    lines.append("/도움말 검색 명령어")
    topics = [f"/도움말 {name}" for name, (key, _) in HELP_TOPICS.items() if allowed(key)]
    if topics:
        lines.append("명령별 사용법 · " + " · ".join(topics))
    return "\n".join(lines)


def usage_for(text, *, admin=False, granted=()):
    """Use the same visible reference for invalid arguments, not hidden commands."""
    head = text.split(maxsplit=1)[0] if text.strip() else ''
    if not head.startswith('/') or COMMAND_ALIASES.get(head.casefold()) in HIDDEN: return None
    # Numeric commands belong to other bots; never infer help from examples.
    if re.fullmatch(r"/\d+", head):
        return None
    head = HEAD_ALIASES.get(head.casefold(), head)
    matches = [line for entries in SECTIONS.values() for key, line in entries
               if key not in HIDDEN and command_allowed(key, admin=admin, granted=granted)
               and re.match(re.escape(head) + r"(?:\s|$)", line, re.IGNORECASE)]
    return "\n".join(["명령어 검색", *matches]) if matches else None


def search_target_number(command, text):
    """Only explicit target slots accept a search result number."""
    patterns = {"user_report": r"/유저", "nickname_report": r"/닉변", "stats user": r"/통계", "membership": r"/입퇴장", "warnings": r"/경고(?:\s+(?:취소|조회))?"}
    pattern = patterns.get(command)
    match = re.fullmatch(pattern + r"\s+([0-9]+)", text) if pattern else None
    if not match:
        return None
    digits = match.group(1)
    return int(digits) if len(digits) <= 2 else 0
