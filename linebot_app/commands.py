from __future__ import annotations

from dataclasses import dataclass


from .command_registry import COMMAND_ALIASES, SETTINGS_ALIASES, COMMANDS, COMPILED_RULES, HEAD_ALIASES, COLLAPSE_WHITESPACE, PERIOD_ALIASES, ANALYSIS_PERIODS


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
    command = "personal" if text in COMMANDS else COMMAND_ALIASES.get(text.casefold())
    for key, pattern, field, numeric in COMPILED_RULES:
        match = pattern.fullmatch(text)
        if match is None:
            continue
        values = {}
        if field:
            argument = match.group(1) or ""
            values[field] = int(argument or 0) if numeric else argument.strip()
        return ParsedCommand(name=key, **values)
    return ParsedCommand(name=command)
