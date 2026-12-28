"""Per-user command cooldowns stored atomically in PostgreSQL."""
import hashlib
import json

DEFAULTS = {
    "통계 나": 3600, "내정보": 3600, "내순위": 1800, "내소통": 600,
    "내기록": 1800, "성장": 3600, "키워드분석": 3600, "레벨": 600, "레벨순위": 600,
}
# Commands newly delegated to non-admins can be limited independently.
COMMAND_COOLDOWNS = {
    "nickname_generate": "닉", "warnings": "경고", "warning_alerts": "경고주의",
    "low_activity": "소통미달", "activity_settings": "소통설정", "membership": "입퇴장",
    "role_settings": "역할설정", "main_room_settings": "본방설정",
    "admin_report_room": "관리자방설정", "keyword_settings": "키워드",
    "welcome_settings": "환영설정", "settings_overview": "설정",
    "weekly_report": "분석", "activity_report": "분석 시간대",
    "user_search": "검색", "search_select": "선택", "mentions": "멘션",
    "user_report": "유저", "nickname_report": "닉변",
    "stats": "통계", "stats day": "통계 날짜", "stats user": "통계 대상",
    "stats all": "통계 전체", "stats group": "통계 대화방", "db": "데이터베이스",
}
for _name in COMMAND_COOLDOWNS.values():
    DEFAULTS.setdefault(_name, 0)
CONFIG_KEY = "command_cooldown_settings"


def format_remaining(seconds):
    hours, rest = divmod(max(0, seconds), 3600)
    minutes, seconds = divmod(rest, 60)
    return " ".join(f"{n}{unit}" for n, unit in
                    ((hours, "시간"), (minutes, "분"), (seconds, "초")) if n) or "0초"


def cooldown_command(text):
    from .command_registry import parse_command
    parsed = parse_command(text).name
    if parsed == "stats me":
        return "통계 나"
    if parsed == "personal":
        head = text.strip().split(maxsplit=1)[0].lstrip("/")
        return head if head in DEFAULTS else None
    return COMMAND_COOLDOWNS.get(parsed)


async def settings_for(db):
    row = await (await db.execute("SELECT value FROM bot_metadata WHERE key=?", (CONFIG_KEY,))).fetchone()
    values = DEFAULTS.copy()
    if row:
        try:
            data = json.loads(row[0])
            for key, seconds in data.items():
                if key in values and type(seconds) is int and 0 <= seconds <= 86400 * 7:
                    values[key] = seconds
        except (ValueError, TypeError, AttributeError):
            pass
    return values


async def set_duration(db, key, seconds):
    if key not in DEFAULTS or type(seconds) is not int or not 0 <= seconds <= 86400 * 7:
        raise ValueError("유효하지 않은 쿨타임입니다.")
    # Serialize edits to avoid losing concurrent changes to different commands.
    async with db.conn.transaction():
        await db.conn.execute("SELECT pg_advisory_xact_lock(724904)")
        values = await settings_for(db)
        values[key] = seconds
        await db.execute("INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                         (CONFIG_KEY, json.dumps(values, ensure_ascii=False)))


async def acquire(db, user_id, command):
    seconds = (await settings_for(db)).get(command, 0)
    if not seconds:
        return 0, None
    key = "cooldown:" + hashlib.sha256(json.dumps([user_id, command]).encode()).hexdigest()
    row = await (await db.execute("""INSERT INTO bot_metadata(key,value)
        VALUES(?,EXTRACT(EPOCH FROM clock_timestamp())::text)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value
        WHERE bot_metadata.value::double precision <= EXTRACT(EPOCH FROM clock_timestamp()) - ?
        RETURNING value""", (key, seconds))).fetchone()
    if row:
        return 0, (key, row[0])
    remaining = await db.conn.fetchval("""SELECT GREATEST(1, CEIL(value::double precision + $2 -
        EXTRACT(EPOCH FROM clock_timestamp())))::int FROM bot_metadata WHERE key=$1""", key, seconds)
    return remaining or 1, None


async def release(db, claim):
    if claim:
        await db.execute("DELETE FROM bot_metadata WHERE key=? AND value=?", claim)
