-- Version 19. Preserve the Python counting decision for detailed reports.
ALTER TABLE messages ADD COLUMN IF NOT EXISTS report_countable boolean;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS counted boolean;

CREATE OR REPLACE FUNCTION bot_ingest_v19(
    evt text, lid text, uid text, room text, kind text, body text, stamp text,
    local_day date, eligible boolean, keyword_text text, targets text[],
    quoted text, everyone boolean, unresolved boolean
) RETURNS TABLE(
    is_new_user boolean, display_name text, display_name_updated_at text,
    is_main boolean, setup_pending boolean, has_keyword boolean
) LANGUAGE plpgsql VOLATILE SECURITY INVOKER AS $$
DECLARE
    mid bigint;
    recipient text;
    credit boolean;
BEGIN
    IF lid IS NOT NULL THEN
        PERFORM pg_advisory_xact_lock(hashtext(room),hashtext(lid));
        IF EXISTS(SELECT FROM unsent_messages WHERE chat_id=room AND line_message_id=lid)
            OR EXISTS(SELECT FROM processed_message_ids WHERE message_id=lid)
        THEN RETURN; END IF;
    END IF;
    -- Roll back both claims on a conflict, including a concurrent legacy writer.
    BEGIN
        IF evt IS NOT NULL THEN
            INSERT INTO processed_events(event_id,processed_at) VALUES(evt,stamp);
        END IF;
        IF lid IS NOT NULL THEN
            INSERT INTO processed_message_ids(message_id) VALUES(lid);
        END IF;
    EXCEPTION WHEN unique_violation THEN RETURN;
    END;
    is_new_user := false;
    IF uid IS NOT NULL THEN
        INSERT INTO users AS u(user_id,first_seen,last_seen,message_count) VALUES(uid,stamp,stamp,1)
        ON CONFLICT(user_id) DO UPDATE SET last_seen=excluded.last_seen,message_count=u.message_count+1
        RETURNING u.first_seen=stamp AND u.message_count=1,u.display_name,u.display_name_updated_at
        INTO is_new_user,display_name,display_name_updated_at;
    END IF;
    is_main := EXISTS(SELECT FROM bot_metadata WHERE key='main_stats_room' AND value=room);
    credit := is_main AND eligible AND uid IS NOT NULL;
    INSERT INTO messages(event_id,line_message_id,user_id,chat_id,message_type,message_text,created_at,report_countable,counted)
    VALUES(evt,lid,uid,room,kind,body,stamp,eligible,credit) RETURNING id INTO mid;
    IF lid IS NOT NULL AND kind IN ('image','video','audio') THEN
        INSERT INTO message_media(message_id) VALUES(mid);
    END IF;
    IF credit THEN
        INSERT INTO user_message_stats AS t(user_id,total_count) VALUES(uid,1)
        ON CONFLICT(user_id) DO UPDATE SET total_count=t.total_count+1;
        INSERT INTO daily_user_message_stats AS d(user_id,activity_date,message_count) VALUES(uid,local_day,1)
        ON CONFLICT(user_id,activity_date) DO UPDATE SET message_count=d.message_count+1;
    END IF;
    IF targets IS NOT NULL THEN
        IF quoted IS NOT NULL THEN
            SELECT user_id INTO recipient FROM messages WHERE chat_id=room AND line_message_id=quoted LIMIT 1;
        END IF;
        INSERT INTO mentions(event_id,chat_id,sender_id,target_id,notification_type,original_text,created_at,status)
        SELECT evt,room,uid,dest,notification,body,stamp,'pending' FROM (
            SELECT DISTINCT unnest(targets) AS dest,'mention' AS notification
            UNION ALL SELECT recipient,'reply' WHERE recipient IS NOT NULL AND recipient<>ALL(targets)
        ) recipients WHERE dest<>uid;
        IF everyone THEN
            INSERT INTO mentions(event_id,chat_id,sender_id,target_id,notification_type,original_text,created_at,status)
            SELECT DISTINCT evt,room,uid,user_id,'all_mention',body,stamp,'pending'
            FROM messages WHERE chat_id=room AND user_id<>uid AND user_id<>ALL(targets)
            AND user_id IS DISTINCT FROM recipient;
        END IF;
        IF unresolved THEN
            INSERT INTO mentions(event_id,chat_id,sender_id,notification_type,original_text,created_at,status)
            VALUES(evt,room,uid,'unresolved',body,stamp,'unresolved');
        END IF;
    END IF;
    setup_pending := uid IS NOT NULL AND EXISTS(
        SELECT FROM keyword_setup_sessions WHERE chat_id=room AND admin_user_id=uid);
    has_keyword := keyword_text IS NOT NULL AND EXISTS(
        SELECT FROM keyword_reactions WHERE keyword=coalesce(nullif(keyword_text,''),body));
    RETURN NEXT;
END;
$$;

-- Register objects before upload. Unlinked objects can be collected after a crash.
CREATE TABLE IF NOT EXISTS media_objects (
    object_key text PRIMARY KEY,
    store_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE media_assets ALTER COLUMN data DROP NOT NULL;
ALTER TABLE media_assets ADD COLUMN object_key text UNIQUE REFERENCES media_objects(object_key);
ALTER TABLE media_assets ADD CONSTRAINT media_one_original CHECK ((data IS NULL) <> (object_key IS NULL));
