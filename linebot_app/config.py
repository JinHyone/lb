"""환경별 설정을 한곳에서 검증하고 제공한다.

환경변수는 배포 환경별 기본값을 담당하고, 운영 중 변경되는 활동 기준은
기존 PostgreSQL bot_metadata 값이 우선한다.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _int_env(name: str, default: int, *, minimum: int | None = None,
             maximum: int | None = None) -> int:
    raw = os.getenv(name)
    try:
        value = default if raw is None or not raw.strip() else int(raw)
    except ValueError as exc:
        raise RuntimeError(f"환경변수 {name}은 정수여야 합니다: {raw!r}") from exc
    if minimum is not None:
        value = max(minimum, value)
    if maximum is not None:
        value = min(maximum, value)
    return value


def _bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise RuntimeError(f"환경변수 {name}은 true/false 값이어야 합니다: {raw!r}")


def _csv_env(name: str, default: str = "") -> tuple[str, ...]:
    return tuple(dict.fromkeys(x.strip() for x in os.getenv(name, default).split(",") if x.strip()))


@dataclass(frozen=True, slots=True)
class Settings:
    line_channel_secret: str
    line_channel_access_token: str
    admin_user_ids: frozenset[str]
    echo_messages: bool
    timezone: str
    retention_days: int
    mention_batch_limit: int
    mention_notifications_enabled: bool
    male_group_emojis: tuple[str, ...]
    female_group_emojis: tuple[str, ...]
    male_daily_min_messages: int
    female_daily_min_messages: int
    warning_alert_threshold: int
    max_reply_chars: int
    public_base_url: str
    export_ttl: int
    export_dir: Path
    log_level: str
    database_url: str
    db_pool_min: int
    db_pool_max: int
    db_command_timeout: int
    cleanup_interval_seconds: int
    profile_cache_ttl_hours: int
    admin_api_token: str
    media_retention_days: int = 0

    @classmethod
    def from_env(cls) -> "Settings":
        pool_min = _int_env("DB_POOL_MIN", 0, minimum=0)
        pool_max = _int_env("DB_POOL_MAX", 3, minimum=max(1, pool_min))
        male_emojis = _csv_env("MALE_GROUP_EMOJIS", "🔭,💫")
        female_emojis = _csv_env("FEMALE_GROUP_EMOJIS", "📡")
        overlap = set(male_emojis) & set(female_emojis)
        if overlap:
            raise RuntimeError("남성/여성 이모티콘 설정이 중복됩니다: " + ", ".join(sorted(overlap)))
        timezone_name = os.getenv("TIMEZONE", "Asia/Seoul").strip() or "Asia/Seoul"
        # 잘못된 타임존을 앱 실행 시점에 명확하게 검출한다.
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise RuntimeError(f"지원하지 않는 TIMEZONE 값입니다: {timezone_name}") from exc
        return cls(
            line_channel_secret=os.getenv("LINE_CHANNEL_SECRET", "").strip(),
            line_channel_access_token=os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "").strip(),
            admin_user_ids=frozenset(_csv_env("ADMIN_USER_IDS")),
            echo_messages=_bool_env("ECHO_MESSAGES"),
            timezone=timezone_name,
            retention_days=_int_env("RETENTION_DAYS", 180, minimum=0),
            media_retention_days=_int_env("MEDIA_RETENTION_DAYS", 0, minimum=0),
            mention_batch_limit=_int_env("MENTION_BATCH_LIMIT", 5, minimum=1, maximum=20),
            mention_notifications_enabled=_bool_env("MENTION_NOTIFICATIONS_ENABLED", False),
            male_group_emojis=male_emojis,
            female_group_emojis=female_emojis,
            male_daily_min_messages=_int_env("MALE_DAILY_MIN_MESSAGES", 80, minimum=1),
            female_daily_min_messages=_int_env("FEMALE_DAILY_MIN_MESSAGES", 60, minimum=1),
            warning_alert_threshold=_int_env("WARNING_ALERT_THRESHOLD", 3, minimum=1),
            max_reply_chars=_int_env("MAX_REPLY_CHARS", 4500, minimum=100),
            public_base_url=os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/"),
            export_ttl=_int_env("EXPORT_TTL", 600, minimum=60),
            export_dir=Path(os.getenv("EXPORT_DIR", "/tmp/line_bot_exports")).expanduser(),
            log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
            database_url=os.getenv("DATABASE_URL", "").strip(),
            db_pool_min=pool_min,
            db_pool_max=pool_max,
            db_command_timeout=_int_env("DB_COMMAND_TIMEOUT", 30, minimum=1),
            cleanup_interval_seconds=_int_env("CLEANUP_INTERVAL_SECONDS", 86400, minimum=60),
            profile_cache_ttl_hours=_int_env("PROFILE_CACHE_TTL_HOURS", 1, minimum=1),
            admin_api_token=os.getenv("ADMIN_API_TOKEN", ""),
        )


settings = Settings.from_env()
