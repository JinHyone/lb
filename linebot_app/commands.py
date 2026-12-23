from __future__ import annotations

import re
from dataclasses import dataclass


COMMAND_ALIASES = {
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
    "/키워드": "keyword_settings",
    "/입퇴장": "membership",
    "/환영설정": "welcome_settings",
    "/본방설정": "main_room_settings",
}


SETTINGS_ALIASES = {"본방": "/본방설정", "관리자방": "/관리자방설정", "주간보고": "/분석 설정", "환영": "/환영설정", "역할": "/역할설정", "권한": "/권한설정", "소통": "/소통설정"}


def normalize_command(text: str) -> str:
    text = text.strip()
    if not text.startswith("/"):
        return text
    head, *tail = text.split(maxsplit=1)
    if head.casefold() in {"/help", "/도움"}:
        head = "/도움말"
    if head == "/설정" and tail:
        key, *arg = tail[0].split(maxsplit=1)
        if key in SETTINGS_ALIASES:
            head, tail = SETTINGS_ALIASES[key], arg
            if arg and arg[0].strip() in {"확인", "조회", "상태"}: arg = ["확인"]; tail = arg
            if arg == ["확인"] and key in {"소통", "환영", "역할", "권한"}: tail = []
            if arg == ["확인"] and key in {"본방", "주간보고"}: return "/설정 " + key + " 확인"
    # Preserve free-form welcome text, nicknames and keyword arguments.
    if head in {"/분석", "/주간보고", "/관리자방설정", "/본방설정", "/도움말", "/통계", "/stats", "/소통미달"}:
        tail = [" ".join(tail[0].split())] if tail else []
    if head == "/분석" and tail:
        tail[0] = {"이번 주":"이번주", "지난 주":"지난주", "한 달":"한달"}.get(tail[0],tail[0])
    return head + (" " + tail[0] if tail else "")


def analysis_period(text: str) -> str | None:
    return {"/분석": "current", "/분석 이번주": "current", "/분석 이번 주": "current", "/분석 지난주": "last", "/주간보고": "last", "/분석 한달": "month", "/분석 한 달": "month"}.get(normalize_command(text))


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
    from .personal import COMMANDS
    command = "personal" if text in COMMANDS else COMMAND_ALIASES.get(text.casefold())
    if re.fullmatch(r"/도움말(?:\s+.+)?", text): command = "help"
    if re.fullmatch(r"/설정(?:\s+.+)?", text): command = "settings_overview"

    stats_match = re.fullmatch(r"/통계\s+-(\d+)", text)
    stats_day_offset = int(stats_match.group(1)) if stats_match else 0
    if stats_match:
        command = "stats day"
    elif command is None and re.fullmatch(r"/통계\s+@.+", text):
        command = "stats user"
    elif re.match(r"^/경고(?:\s|$)", text):
        command = "warnings"

    low_activity_match = re.fullmatch(r"/소통미달(?:\s+-(\d+))?", text)
    low_activity_offset = (
        int(low_activity_match.group(1) or 0) if low_activity_match else 0
    )
    if low_activity_match:
        command = "low_activity"

    if re.fullmatch(r"/입퇴장(?:\s+(.+))?", text):
        command = "membership"

    activity_settings_match = re.fullmatch(r"/소통설정(?:\s+(.+))?", text)
    activity_settings_argument = (
        activity_settings_match.group(1).strip()
        if activity_settings_match and activity_settings_match.group(1)
        else ""
    )
    if activity_settings_match:
        command = "activity_settings"

    role_settings_match = re.fullmatch(r"/역할설정(?:\s+(.+))?", text)
    role_settings_argument = (
        role_settings_match.group(1).strip()
        if role_settings_match and role_settings_match.group(1)
        else ""
    )
    if role_settings_match:
        command = "role_settings"

    permission_settings_match = re.fullmatch(r"/권한설정(?:\s+(.+))?", text)
    permission_settings_argument = (permission_settings_match.group(1).strip() if permission_settings_match and permission_settings_match.group(1) else "")
    if permission_settings_match:
        command = "permission_settings"

    keyword_settings_match = re.fullmatch(r"/키워드(?:\s+(.+))?", text)
    keyword_settings_argument = (
        keyword_settings_match.group(1).strip()
        if keyword_settings_match and keyword_settings_match.group(1)
        else ""
    )
    if keyword_settings_match:
        command = "keyword_settings"

    welcome_settings_match = re.fullmatch(r"/환영설정(?:[ \t]+([\s\S]*))?", text)
    welcome_settings_argument = (
        welcome_settings_match.group(1).strip()
        if welcome_settings_match and welcome_settings_match.group(1) is not None
        else ""
    )
    if welcome_settings_match:
        command = "welcome_settings"

    main_room_match = re.fullmatch(r"/본방설정(?:[ \t]+(.+))?", text)
    main_room_settings_argument = main_room_match.group(1).strip() if main_room_match and main_room_match.group(1) else ""
    if main_room_match:
        command = "main_room_settings"

    if re.fullmatch(r"/검색(?:\s+.+)?", text): command = "user_search"
    if re.fullmatch(r"/유저(?:\s+.+)?", text): command = "user_report"
    if re.fullmatch(r"/닉변(?:\s+.+)?", text): command = "nickname_report"
    if re.fullmatch(r"/분석\s+시간대(?:\s+.*)?", text): command = "activity_report"
    elif re.fullmatch(r"/(?:분석|주간보고)(?:\s+.*)?", text): command = "weekly_report"

    if re.fullmatch(r"/관리자방설정(?:\s+.*)?", text): command = "admin_report_room"

    return ParsedCommand(
        name=command,
        stats_day_offset=stats_day_offset,
        low_activity_offset=low_activity_offset,
        activity_settings_argument=activity_settings_argument,
        keyword_settings_argument=keyword_settings_argument,
        role_settings_argument=role_settings_argument,
        permission_settings_argument=permission_settings_argument,
        welcome_settings_argument=welcome_settings_argument,
        main_room_settings_argument=main_room_settings_argument,
    )
