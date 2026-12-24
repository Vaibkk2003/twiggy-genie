-- 003: Genie agent conversations, stored server-side so context survives across requests.

CREATE TABLE IF NOT EXISTS conversations (
    id          VARCHAR(36) PRIMARY KEY,                   -- uuid4
    user_id     INTEGER     NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    contents    JSONB       NOT NULL DEFAULT '[]'::jsonb,  -- Gemini turns incl. tool calls/results
    transcript  JSONB       NOT NULL DEFAULT '[]'::jsonb,  -- what the UI shows: messages + tool traces
    state       JSONB       NOT NULL DEFAULT '{}'::jsonb,  -- confirmation-gate state (pending preview)
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_conversations_user ON conversations(user_id, updated_at DESC);
