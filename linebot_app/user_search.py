"""Bounded, literal nickname lookup; never expose internal user IDs in chat."""
from .database import db_connect

async def search_users(query):
    query = query.strip()[:100]
    if not query: return []
    async with db_connect() as db:
        result = await (await db.execute("""SELECT u.user_id,u.display_name,u.last_seen FROM users u
            WHERE strpos(lower(coalesce(u.display_name,'')),lower(?))>0 OR EXISTS
            (SELECT 1 FROM nickname_history h WHERE h.user_id=u.user_id AND
            (strpos(lower(h.old_name),lower(?))>0 OR strpos(lower(h.new_name),lower(?))>0))
            ORDER BY u.last_seen DESC,u.user_id LIMIT 21""",(query,query,query))).fetchall()
    return [dict(r) for r in result]

async def remember_results(chat, caller, found):
    import json, time, hashlib
    key = 'search:' + hashlib.sha256(json.dumps([chat,caller]).encode()).hexdigest()
    async with db_connect() as db:
        await db.execute('INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,json.dumps([time.time()+300, [r['user_id'] for r in found[:20]]])))

async def selected_user(chat, caller, number):
    import json, time, hashlib
    key = 'search:' + hashlib.sha256(json.dumps([chat,caller]).encode()).hexdigest()
    async with db_connect() as db:
        row = await (await db.execute('SELECT value FROM bot_metadata WHERE key=?',(key,))).fetchone()
        if not row: return None
        expires, ids = json.loads(row['value'])
        if expires < time.time() or not 1 <= number <= len(ids): return None
        result = await (await db.execute('SELECT user_id,display_name FROM users WHERE user_id=?',(ids[number-1],))).fetchone()
        return dict(result) if result else None
