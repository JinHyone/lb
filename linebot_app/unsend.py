"""Track LINE unsend events for the separate administrator history view."""
from .database import db_connect
from .line_utils import event_occurred_at, field, source_identity


async def lock_message(db, chat_id, message_id):
    # Serialize a message and its unsend event across all webhook workers.
    await db.execute("SELECT pg_advisory_xact_lock(hashtext(?),hashtext(?))", (chat_id, str(message_id)))


async def handle_unsend(event):
    _, chat_id, _ = source_identity(field(event, "source"))
    message_id = field(field(event, "unsend"), "message_id", "messageId")
    if not chat_id or not message_id:
        return
    stamp = event_occurred_at(event)
    async with db_connect() as db:
        async with db.conn.transaction():
            await lock_message(db, chat_id, message_id)
            await db.execute("""INSERT INTO unsent_messages(chat_id,line_message_id,unsent_at)
                VALUES(?,?,?) ON CONFLICT DO NOTHING""", (chat_id, str(message_id), stamp))
            changed = await (await db.execute("""UPDATE messages SET unsent_at=?
                WHERE chat_id=? AND line_message_id=? AND unsent_at IS NULL RETURNING id,event_id""",
                (stamp, chat_id, str(message_id)))).fetchall()
            if not changed:
                return
            # Remove queued copies of the text from mention notifications.
            for row in changed:
                if row["event_id"]:
                    await db.execute("DELETE FROM mentions WHERE event_id=?", (row["event_id"],))
            # Rebuild this room's keyword index without the unsent content.
            await db.execute("SELECT pg_advisory_xact_lock(724902)")
            await db.execute("DELETE FROM keyword_index_state WHERE room=?", (chat_id,))
