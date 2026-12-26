ALTER TABLE chunks ADD COLUMN IF NOT EXISTS search_text text NOT NULL DEFAULT '';
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS search_vector tsvector;

DROP INDEX IF EXISTS idx_chunks_content_fts;
CREATE INDEX IF NOT EXISTS idx_chunks_search_vector
    ON chunks USING GIN (search_vector);
