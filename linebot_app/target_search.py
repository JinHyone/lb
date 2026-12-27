"""Shared search selection helpers. Selection expires with the original search."""
import hashlib
import json
import time
async def search_users(query):
    from .services import search_users as search
    return await search(query)


async def remember_results(chat, caller, rows):
    from .services import remember_results as remember
    await remember(chat, caller, rows)


def search_key(chat, caller):
    return 'search:' + hashlib.sha256(json.dumps([chat, caller]).encode()).hexdigest()


async def recent(db, chat, caller):
    row = await (await db.execute("SELECT value FROM bot_metadata WHERE key=?", (search_key(chat, caller),))).fetchone()
    if not row:
        return []
    try:
        expiry, ids = json.loads(row[0])
        if expiry < time.time():
            return []
        rows = await db.conn.fetch("SELECT user_id,display_name,last_seen FROM users WHERE user_id=ANY($1::text[])", ids)
        by_id = {r['user_id']: dict(r) for r in rows}
        return [by_id[uid] for uid in ids if uid in by_id]
    except (ValueError, TypeError):
        return []


def format_results(found):
    return "\n".join(["닉네임 검색 · 5분간 번호 사용", *[
        f"{i}. {r['display_name'] or '이름 미확인'} · {r['last_seen'][:10]}"
        for i, r in enumerate(found[:20], 1)
    ], *(["검색어를 더 구체적으로 입력해 주세요."] if len(found)>20 else []),
       "예: /유저 1 · /통계 1 · /닉변 1"])


async def choose(db, chat, caller, number):
    rows = await recent(db, chat, caller)
    if not 1 <= number <= len(rows):
        return None
    # Preserve original expiry for the selection.
    key = 'search_pick:' + search_key(chat, caller)[7:]
    source = await (await db.execute("SELECT value FROM bot_metadata WHERE key=?", (search_key(chat, caller),))).fetchone()
    expiry = json.loads(source[0])[0]
    await db.execute("INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     (key, json.dumps([expiry, rows[number-1]['user_id']])))
    return rows[number-1]


async def chosen(db, chat, caller):
    key = 'search_pick:' + search_key(chat, caller)[7:]
    row = await (await db.execute("SELECT value FROM bot_metadata WHERE key=?", (key,))).fetchone()
    if not row:
        return None
    try:
        expiry, uid = json.loads(row[0])
        if expiry < time.time():
            return None
        return await (await db.execute("SELECT user_id,display_name FROM users WHERE user_id=?", (uid,))).fetchone()
    except (ValueError, TypeError):
        return None


async def resolve_name(chat, caller, query):
    rows = await search_users(query)
    exact = [r for r in rows if (r['display_name'] or '').casefold() == query.casefold()]
    if len(exact) == 1:
        return exact[0], []
    if len(exact) > 1:
        rows = exact
    if len(rows) == 1:
        return rows[0], []
    if rows:
        await remember_results(chat, caller, rows)
    return None, rows
