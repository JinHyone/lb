"""Shared, live activity thresholds for LINE and the dashboard."""
import json
from .config import settings
from .reports import meta, put

KEYS = ("male_min", "female_min", "male_emojis", "female_emojis")

async def read_activity(db):
    defaults = dict(male_min=settings.male_daily_min_messages,
                    female_min=settings.female_daily_min_messages,
                    male_emojis=list(settings.male_group_emojis),
                    female_emojis=list(settings.female_group_emojis))
    for key in KEYS:
        value = await meta(db, "activity_" + key)
        if value is not None:
            try:
                parsed = json.loads(value)
                if key.endswith("_min") and type(parsed) is int and 1 <= parsed <= 100000:
                    defaults[key] = parsed
                elif key.endswith("_emojis") and isinstance(parsed, list):
                    defaults[key] = parsed
            except (ValueError, TypeError):
                pass
    return defaults

async def update_activity(db, changes):
    async with db.conn.transaction():
        await db.conn.execute("SELECT pg_advisory_xact_lock(724906)")
        values = await read_activity(db)
        if any(k not in KEYS for k in changes):
            raise ValueError("알 수 없는 소통 설정입니다.")
        values.update(changes)
        for key in ("male_min", "female_min"):
            if type(values[key]) is not int or not 1 <= values[key] <= 100000:
                raise ValueError("기준은 1~100000 사이의 정수여야 합니다.")
        for key in ("male_emojis", "female_emojis"):
            items = values[key]
            if not isinstance(items, (list, tuple)) or len(items) > 20 or any(
                not isinstance(x, str) or not x or len(x) > 16 or any(c.isspace() for c in x) for x in items
            ):
                raise ValueError("이모티콘은 공백 없이 최대 20개까지 입력하세요.")
            values[key] = list(dict.fromkeys(items))
        if set(values["male_emojis"]) & set(values["female_emojis"]):
            raise ValueError("남성·여성 이모티콘이 중복됩니다.")
        for key in changes:
            await put(db, "activity_" + key, json.dumps(values[key], ensure_ascii=False))
        return values

def classify(name, values):
    male = any(e in (name or "") for e in values["male_emojis"] if e)
    female = any(e in (name or "") for e in values["female_emojis"] if e)
    if male != female:
        return ("남성", values["male_min"]) if male else ("여성", values["female_min"])
    return None
