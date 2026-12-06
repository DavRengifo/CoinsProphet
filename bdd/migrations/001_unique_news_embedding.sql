-- One embedding per news article.
--
-- Until December 2026 the worker stored a new embedding for every article on
-- every collection cycle (every 15 minutes), because it took the id returned by
-- "INSERT ... ON CONFLICT DO UPDATE ... RETURNING id" as proof that the article
-- was new. This script keeps the oldest embedding of each article, deletes the
-- copies, then adds a unique index so that a duplicate can never be stored again.
--
-- Idempotent: the deploy job runs every file of bdd/migrations on each deploy.

BEGIN;

DELETE FROM embeddings_news
WHERE id NOT IN (
    SELECT DISTINCT ON (news_id) id
    FROM embeddings_news
    ORDER BY news_id, created_at, id
);

CREATE UNIQUE INDEX IF NOT EXISTS embeddings_news_news_id_key
    ON embeddings_news (news_id);

COMMIT;
