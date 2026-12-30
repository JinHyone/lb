-- Read-only. Run manually against the target database.
-- PostgreSQL relation sizes include indexes and TOAST in total_bytes.
SELECT pg_size_pretty(pg_database_size(current_database())) AS database_size;
SELECT schemaname, relname, pg_size_pretty(pg_total_relation_size(relid)) AS total_size,
       pg_total_relation_size(relid) AS total_bytes,
       n_live_tup AS estimated_rows, n_dead_tup AS estimated_dead_rows
FROM pg_stat_user_tables
ORDER BY pg_total_relation_size(relid) DESC
LIMIT 25;

SELECT count(*) AS media_references,
       count(asset_hash) AS deduplicated_references,
       count(*) FILTER (WHERE data IS NOT NULL) AS legacy_inline_references
FROM message_media WHERE status='ready';

SELECT count(*) AS unique_assets, coalesce(sum(size_bytes),0) AS original_bytes,
       coalesce(sum(octet_length(thumbnail)),0) AS thumbnail_bytes
FROM media_assets;

SELECT count(*) FILTER (WHERE object_key IS NOT NULL) AS external_assets,
       coalesce(sum(size_bytes) FILTER (WHERE object_key IS NOT NULL),0) AS external_bytes,
       coalesce(sum(size_bytes) FILTER (WHERE data IS NOT NULL),0) AS postgres_original_bytes
FROM media_assets;
SELECT count(*) AS unclassified_legacy_texts FROM messages
WHERE message_type='text' AND report_countable IS NULL;
