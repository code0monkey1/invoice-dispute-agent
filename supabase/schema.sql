-- InvoiceChaser Supabase Schema
-- Run once in the Supabase SQL editor (Project > SQL Editor > New query).
-- Safe to re-run: all statements use IF NOT EXISTS / ON CONFLICT DO NOTHING.

CREATE TABLE IF NOT EXISTS users (
    id                    TEXT PRIMARY KEY,
    email                 TEXT UNIQUE,
    name                  TEXT,
    picture               TEXT,
    gmail_access_token    TEXT,
    gmail_refresh_token   TEXT,
    gmail_connected_at    TEXT,
    gmail_history_id      TEXT,
    is_guest              BOOLEAN NOT NULL DEFAULT FALSE,
    created_at            TEXT DEFAULT to_char(NOW(), 'YYYY-MM-DD HH24:MI:SS')
);

-- Migrations for tables that may pre-date the columns above.
ALTER TABLE users ADD COLUMN IF NOT EXISTS is_guest BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE users ALTER COLUMN email DROP NOT NULL;
-- Legacy Telegram columns are left in place if they already exist; we just
-- stop reading or writing them. They can be dropped manually later if desired.

CREATE TABLE IF NOT EXISTS invoices (
    id                TEXT PRIMARY KEY,
    user_id           TEXT NOT NULL REFERENCES users(id),
    client_name       TEXT NOT NULL,
    client_email      TEXT NOT NULL,
    invoice_amount    REAL NOT NULL,
    amount_paid       REAL NOT NULL DEFAULT 0,
    days_overdue      INTEGER NOT NULL DEFAULT 0,  -- when the invoice was added; see due_date
    due_date          TEXT,
    jurisdiction      TEXT,
    escalation_level  INTEGER NOT NULL DEFAULT 0,
    gmail_thread_id   TEXT,
    gmail_message_ids TEXT DEFAULT '[]',
    reply_token       TEXT UNIQUE,
    invoice_file_path TEXT,
    invoice_file_name TEXT,
    invoice_file_mime TEXT,
    invoice_file_size INTEGER,
    sender_name       TEXT,
    sender_business   TEXT,
    sender_email      TEXT,
    status            TEXT NOT NULL DEFAULT 'active',
    follow_up_date    TEXT,
    created_at        TEXT DEFAULT to_char(NOW(), 'YYYY-MM-DD HH24:MI:SS'),
    updated_at        TEXT DEFAULT to_char(NOW(), 'YYYY-MM-DD HH24:MI:SS')
);

ALTER TABLE invoices ADD COLUMN IF NOT EXISTS amount_paid REAL NOT NULL DEFAULT 0;
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS invoice_file_path TEXT;
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS invoice_file_name TEXT;
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS invoice_file_mime TEXT;
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS invoice_file_size INTEGER;
ALTER TABLE invoices ALTER COLUMN status SET DEFAULT 'active';
-- Reply tracking: approved emails carry Reply-To inv-<reply_token>@<inbound domain>.
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS reply_token TEXT UNIQUE;
-- Promise to pay: set with status "pending" when the user approves mark_invoice_pending.
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS follow_up_date TEXT;
-- Days overdue are counted from this (YYYY-MM-DD) on every read. NULL for invoices added
-- before the column existed: src/domain/invoice.py counts on from days_overdue and created_at.
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS due_date TEXT;

CREATE TABLE IF NOT EXISTS communication_history (
    id          BIGSERIAL PRIMARY KEY,
    invoice_id  TEXT NOT NULL REFERENCES invoices(id),
    user_id     TEXT REFERENCES users(id),
    type        TEXT NOT NULL,
    subject     TEXT,
    content     TEXT,
    direction   TEXT NOT NULL DEFAULT 'outbound',
    timestamp   TEXT DEFAULT to_char(NOW(), 'YYYY-MM-DD HH24:MI:SS')
);

-- Migration: add user_id to communication_history, backfill from invoices, then enforce NOT NULL.
ALTER TABLE communication_history ADD COLUMN IF NOT EXISTS user_id TEXT REFERENCES users(id);
UPDATE communication_history c
   SET user_id = i.user_id
  FROM invoices i
 WHERE c.invoice_id = i.id AND c.user_id IS NULL;
CREATE INDEX IF NOT EXISTS idx_communication_user ON communication_history(user_id);
CREATE INDEX IF NOT EXISTS idx_communication_invoice ON communication_history(invoice_id);
-- A user's invoices, newest first (get_invoices_by_user: every dashboard load and
-- every chat message). Also serves the guest -> account migration's user_id filter.
CREATE INDEX IF NOT EXISTS idx_invoices_user_created ON invoices (user_id, created_at DESC);

-- Legacy 'guest' row preserved for any rows still pointing at it.
-- New unauthenticated visitors get their own guest-<uuid> rows instead (see src/db.py:ensure_guest_user).
INSERT INTO users (id, email, name, is_guest)
VALUES ('guest', NULL, 'Legacy Shared Guest', TRUE)
ON CONFLICT (id) DO NOTHING;

-- Private bucket for original invoice uploads. Server-side service role uploads bypass RLS.
INSERT INTO storage.buckets (id, name, public)
VALUES ('invoice-files', 'invoice-files', false)
ON CONFLICT (id) DO NOTHING;

-- Sender profile (used by the Invoice Generator module).
ALTER TABLE users ADD COLUMN IF NOT EXISTS sender_profile JSONB NOT NULL DEFAULT '{}'::jsonb;

-- Only the backend reads or writes these tables, through the REST API with the
-- service role key (which bypasses RLS). Keep them away from the public API:
-- RLS on with no policies, so the anon/authenticated keys get no rows, and those
-- roles' privileges revoked, so the tables aren't even discoverable (e.g. in the
-- GraphQL schema at /graphql/v1). Supabase grants anon and authenticated full
-- privileges on every table `postgres` creates in public, so both are needed.
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE invoices ENABLE ROW LEVEL SECURITY;
ALTER TABLE communication_history ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON users, invoices, communication_history FROM anon, authenticated;
REVOKE ALL ON SEQUENCE communication_history_id_seq FROM anon, authenticated;

-- ---------------------------------------------------------------------------
-- Agent traces (src/observability/tracer.py). One row per agent run (a chat
-- message, an escalation, a resume after a human decision, a client reply),
-- and one row per step of it: model calls, tool calls, refused tools,
-- interrupts, human decisions, sent emails. Text is redacted before it is
-- written. Times are TIMESTAMPTZ (unlike the TEXT columns above) because
-- retention needs date arithmetic and the trace viewer needs ms ordering.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agent_runs (
    id              TEXT PRIMARY KEY,
    user_id         TEXT,                     -- owner at the time; access goes through the invoice
    invoice_id      TEXT REFERENCES invoices(id) ON DELETE CASCADE,
    kind            TEXT NOT NULL,            -- chat | escalate | resume | inbound_reply | cli
    status          TEXT NOT NULL,            -- ok | interrupted | error
    prompt_version  TEXT,
    model           TEXT,
    level_start     INTEGER,
    level_end       INTEGER,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at        TIMESTAMPTZ,
    latency_ms      INTEGER,
    input_tokens    INTEGER,
    output_tokens   INTEGER,
    cost_usd        NUMERIC(12, 8),
    step_count      INTEGER,
    error           TEXT
);

CREATE TABLE IF NOT EXISTS agent_trace_steps (
    id            BIGSERIAL PRIMARY KEY,
    run_id        TEXT NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE,
    seq           INTEGER NOT NULL,
    type          TEXT NOT NULL,              -- model_call | tool_call | gate_blocked | interrupt | human_decision | email_send
    name          TEXT,
    payload       JSONB NOT NULL DEFAULT '{}'::jsonb,
    latency_ms    INTEGER,
    input_tokens  INTEGER,
    output_tokens INTEGER,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (run_id, seq)
);

-- The trace viewer: an invoice's runs, newest first. The UNIQUE above serves step lookups.
CREATE INDEX IF NOT EXISTS idx_agent_runs_invoice_started ON agent_runs (invoice_id, started_at DESC);
-- Guest -> account migration, and the retention purge.
CREATE INDEX IF NOT EXISTS idx_agent_runs_user ON agent_runs (user_id);
CREATE INDEX IF NOT EXISTS idx_agent_runs_started ON agent_runs (started_at);

-- Only the server (service role, which bypasses RLS) reads or writes traces.
-- With RLS on and no policies, the public anon key can't read them via PostgREST.
ALTER TABLE agent_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_trace_steps ENABLE ROW LEVEL SECURITY;
-- And not even discoverable (e.g. in the GraphQL schema) to the public or signed-in roles.
REVOKE ALL ON agent_runs, agent_trace_steps FROM anon, authenticated;
REVOKE ALL ON SEQUENCE agent_trace_steps_id_seq FROM anon, authenticated;

-- Keep traces for 30 days. Steps go with their run (ON DELETE CASCADE).
-- Re-running reschedules the same named job.
CREATE EXTENSION IF NOT EXISTS pg_cron;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_cron') THEN
        PERFORM cron.schedule(
            'purge-agent-traces',
            '15 3 * * *',
            $job$DELETE FROM agent_runs WHERE started_at < NOW() - INTERVAL '30 days'$job$
        );
    END IF;
END $$;

-- ============================================================================
-- Agent conversation store (LangGraph checkpoints)
-- ============================================================================
-- The app connects as this role (DATABASE_URL, transaction pooler 6543) instead
-- of `postgres`: it can only reach the tables it creates, and those tables don't
-- get Supabase's default anon/authenticated grants (which apply to tables that
-- `postgres` creates). The timeouts stop a stuck client from holding locks.
-- The password is never in this file. Set or rotate it out of band with a SCRAM
-- verifier generated locally, then update DATABASE_URL in Vercel and redeploy:
--   ALTER ROLE langgraph_checkpointer PASSWORD 'SCRAM-SHA-256$4096:...';
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'langgraph_checkpointer') THEN
        CREATE ROLE langgraph_checkpointer WITH LOGIN;
    END IF;
END $$;
GRANT USAGE, CREATE ON SCHEMA public TO langgraph_checkpointer;
-- No per-role connection limit: Supavisor opens server connections up to its own
-- pool size, and a lower role limit would reject them mid-request.
ALTER ROLE langgraph_checkpointer CONNECTION LIMIT -1;
-- Lets `postgres` (SQL editor, MCP, this file) manage the tables the role owns.
GRANT langgraph_checkpointer TO postgres;
ALTER ROLE langgraph_checkpointer SET statement_timeout = '15s';
ALTER ROLE langgraph_checkpointer SET idle_in_transaction_session_timeout = '30s';

-- The tables themselves are created by `python -m src.checkpoint_setup` (LangGraph
-- owns their DDL and migrations), which also applies this lockdown as their owner.
-- It is repeated here so re-running this file keeps them away from the public
-- API like the trace tables: RLS on with no policies, and no anon/authenticated
-- privileges. The owning role bypasses RLS, so the app is unaffected.
DO $$
DECLARE
    t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['checkpoints', 'checkpoint_blobs', 'checkpoint_writes', 'checkpoint_migrations'] LOOP
        IF EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'public' AND tablename = t) THEN
            EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
            EXECUTE format('REVOKE ALL ON public.%I FROM anon, authenticated', t);
        END IF;
    END LOOP;
END $$;

-- Conversation summaries (generated only when an invoice is opened).
-- Additive migration: this entire block is safe to apply again.
CREATE TABLE IF NOT EXISTS invoice_conversation_summaries (
    invoice_id      TEXT PRIMARY KEY REFERENCES invoices(id) ON DELETE CASCADE,
    summary         TEXT,
    source_version  TEXT,
    generated_at    TIMESTAMPTZ,
    status          TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'refreshing', 'current', 'failed')),
    target_version  TEXT,
    lease_token     UUID,
    lease_until     TIMESTAMPTZ,
    retry_after     TIMESTAMPTZ,
    progress        JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_code      TEXT
);
ALTER TABLE invoice_conversation_summaries ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON invoice_conversation_summaries FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON invoice_conversation_summaries TO service_role;

-- Service-only invoker functions: no elevated search path or database role.
CREATE OR REPLACE FUNCTION claim_invoice_summary(p_invoice_id TEXT, p_version TEXT, p_token UUID)
RETURNS SETOF invoice_conversation_summaries
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    INSERT INTO invoice_conversation_summaries(invoice_id)
    VALUES (p_invoice_id) ON CONFLICT (invoice_id) DO NOTHING;
    RETURN QUERY
    UPDATE invoice_conversation_summaries s
       SET status = 'refreshing', lease_token = p_token,
           lease_until = clock_timestamp() + interval '50 seconds',
           progress = CASE WHEN s.target_version = p_version THEN s.progress ELSE '{}'::jsonb END,
           target_version = p_version, error_code = NULL, retry_after = NULL
     WHERE s.invoice_id = p_invoice_id
       AND s.source_version IS DISTINCT FROM p_version
       AND (s.lease_until IS NULL OR s.lease_until <= clock_timestamp())
       AND (s.retry_after IS NULL OR s.retry_after <= clock_timestamp())
    RETURNING s.*;
END $$;

CREATE OR REPLACE FUNCTION publish_invoice_summary(p_invoice_id TEXT, p_token UUID, p_version TEXT, p_summary TEXT)
RETURNS BOOLEAN LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    UPDATE invoice_conversation_summaries
       SET summary = p_summary, source_version = p_version,
           generated_at = clock_timestamp(), status = 'current',
           lease_token = NULL, lease_until = NULL, retry_after = NULL,
           progress = '{}'::jsonb, error_code = NULL
     WHERE invoice_id = p_invoice_id AND lease_token = p_token
       AND target_version = p_version AND lease_until > clock_timestamp();
    RETURN FOUND;
END $$;

CREATE OR REPLACE FUNCTION progress_invoice_summary(p_invoice_id TEXT, p_token UUID, p_version TEXT, p_progress JSONB)
RETURNS BOOLEAN LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    UPDATE invoice_conversation_summaries SET progress = p_progress
     WHERE invoice_id = p_invoice_id AND lease_token = p_token
       AND target_version = p_version AND lease_until > clock_timestamp();
    RETURN FOUND;
END $$;

CREATE OR REPLACE FUNCTION release_invoice_summary(p_invoice_id TEXT, p_token UUID, p_error TEXT)
RETURNS BOOLEAN LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    UPDATE invoice_conversation_summaries
       SET status = CASE WHEN p_error IS NULL THEN 'pending' ELSE 'failed' END,
           error_code = p_error, lease_token = NULL, lease_until = NULL,
           retry_after = CASE WHEN p_error IS NULL THEN NULL ELSE clock_timestamp() + interval '30 seconds' END
     WHERE invoice_id = p_invoice_id AND lease_token = p_token
       AND lease_until > clock_timestamp();
    RETURN FOUND;
END $$;

REVOKE ALL ON FUNCTION claim_invoice_summary(TEXT,TEXT,UUID) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION publish_invoice_summary(TEXT,UUID,TEXT,TEXT) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION progress_invoice_summary(TEXT,UUID,TEXT,JSONB) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION release_invoice_summary(TEXT,UUID,TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION claim_invoice_summary(TEXT,TEXT,UUID) TO service_role;
GRANT EXECUTE ON FUNCTION publish_invoice_summary(TEXT,UUID,TEXT,TEXT) TO service_role;
GRANT EXECUTE ON FUNCTION progress_invoice_summary(TEXT,UUID,TEXT,JSONB) TO service_role;
GRANT EXECUTE ON FUNCTION release_invoice_summary(TEXT,UUID,TEXT) TO service_role;

-- Dashboard metadata only: full subjects/bodies are fetched on explicit history.
CREATE OR REPLACE FUNCTION invoice_communication_overviews(p_invoice_ids TEXT[])
RETURNS TABLE(invoice_id TEXT, communication_count BIGINT, outbound_count BIGINT, last_communication_direction TEXT)
LANGUAGE sql STABLE SET search_path = public, pg_temp AS $$
    SELECT c.invoice_id, count(*), count(*) FILTER (WHERE c.direction = 'outbound'),
           (array_agg(c.direction ORDER BY c.timestamp DESC, c.id DESC))[1]
      FROM communication_history c WHERE c.invoice_id = ANY(p_invoice_ids)
     GROUP BY c.invoice_id;
$$;
REVOKE ALL ON FUNCTION invoice_communication_overviews(TEXT[]) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION invoice_communication_overviews(TEXT[]) TO service_role;

-- ---------------------------------------------------------------------------
-- Payment details a client sent (src/usecases/payment_proofs.py): what the email
-- or its PDFs say, how that compares with the invoice, and what the owner decided.
-- The PDFs are in the private invoice-files bucket under proofs/<user id>/.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS payment_proofs (
    id             TEXT PRIMARY KEY,
    invoice_id     TEXT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    user_id        TEXT NOT NULL,
    email_id       TEXT UNIQUE,            -- Resend's id, so a webhook delivered twice counts once
    email_subject  TEXT,
    email_text     TEXT,
    verdict        TEXT NOT NULL,          -- matches | partial | unclear | mismatch | unreadable
    status         TEXT NOT NULL DEFAULT 'waiting',  -- waiting | accepted | recorded | dismissed | undone
    claim          JSONB NOT NULL DEFAULT '{}'::jsonb,
    checks         JSONB NOT NULL DEFAULT '[]'::jsonb,
    reference_key  TEXT,                   -- transaction reference, normalized to spot reuse
    files          JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at     TEXT,
    decided_at     TEXT
);
CREATE INDEX IF NOT EXISTS idx_payment_proofs_invoice ON payment_proofs(invoice_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_payment_proofs_user ON payment_proofs(user_id, created_at DESC);
ALTER TABLE payment_proofs ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON payment_proofs FROM anon, authenticated;
