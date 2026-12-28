"""Per-user command cooldowns stored atomically in PostgreSQL."""
import hashlib
import json

DEFAULTS = {
    "통계 나": 3600, "내정보": 3600, "내순위": 1800, "내소통": 600,
    "내기록": 1800, "성장": 3600, "키워드분석": 3600, "레벨": 600, "레벨순위": 600,
}
CONFIG_KEY = "command_cooldown_settings"


def format_remaining(seconds):
    hours, rest = divmod(max(0, seconds), 3600)
    minutes, seconds = divmod(rest, 60)
    return " ".join(f"{n}{unit}" for n, unit in
                    ((hours, "시간"), (minutes, "분"), (seconds, "초")) if n) or "0초"


def cooldown_command(text):
    words = text.strip().split()
    if not words:
        return None
    head = words[0].lstrip("/")
    if head == "통계":
        return "통계 나" if words[1:] == ["나"] else None
    if head == "stats":
        return "통계 나" if words[1:] == ["me"] else None
    if head in ("성장", "키워드분석"):
        return head
    return head if len(words) == 1 and head in DEFAULTS else None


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
