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
