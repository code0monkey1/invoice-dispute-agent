"""The agent's conversation store: Postgres when configured, never memory in its place.

No network: the check's connection and the pool's connections are faked.
"""
from contextlib import contextmanager

import psycopg
import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import PoolTimeout

import src.checkpointer as cp
from src.ports import ConversationStoreUnavailable

URL = "postgresql://langgraph_checkpointer.ref:s3cretPw@aws-1-us-east-1.pooler.supabase.com:6543/postgres"


class FakeProbe:
    """Stands in for the startup connection: answers the migration-version query."""
    def __init__(self, version=None, error=None):
        self.version, self.error, self.calls = version, error, []

    def __call__(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if isinstance(self.error, psycopg.OperationalError):
            raise self.error
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, *args):
        if self.error:
            raise self.error
        probe = self

        class Result:
            def fetchone(self):
                return {"v": probe.version}
        return Result()


LATEST = len(PostgresSaver.MIGRATIONS) - 1


@pytest.fixture
def clock(monkeypatch):
    now = {"t": 1000.0}
    monkeypatch.setattr(cp.time, "monotonic", lambda: now["t"])
    return now


@pytest.fixture
def pooled(monkeypatch):
    """The pool's own connections: yields pooled["conn"], or raises pooled["error"]."""
    state = {"conn": object(), "error": None}

    @contextmanager
    def connection(self, timeout=None):
        if state["error"]:
            raise state["error"]
        yield state["conn"]
    monkeypatch.setattr(cp.ConnectionPool, "connection", connection)
    return state


def probe(monkeypatch, **kw):
    fake = FakeProbe(**kw)
    monkeypatch.setattr(cp, "_connect", fake)
    return fake


@pytest.fixture
def make():
    pools = []

    def build(url=URL):
        saver, status = cp.make_checkpointer(url)
        if isinstance(saver, PostgresSaver):
            pools.append(saver.conn)
        return saver, status
    yield build
    for pool in pools:
        pool.close()


@pytest.mark.parametrize("url", [None, "", "   "])
def test_without_a_database_url_a_local_run_uses_memory(monkeypatch, make, url):
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    fake = probe(monkeypatch, version=LATEST)
    saver, status = make(url)
    assert type(saver) is MemorySaver
    assert status() == {"store": "memory", "reason": "not_configured"}
    assert fake.calls == []


def test_production_without_a_database_url_refuses_conversations(monkeypatch, make):
    monkeypatch.setenv("VERCEL_ENV", "production")
    saver, status = make("")
    assert status() == {"store": "unavailable", "reason": "not_configured"}
    config = {"configurable": {"thread_id": "t"}}
    with pytest.raises(ConversationStoreUnavailable):
        saver.get_tuple(config)
    with pytest.raises(ConversationStoreUnavailable):
        saver.put(config, {}, {}, {})


def test_an_unreachable_database_is_reported_without_leaking_the_secret(monkeypatch, make):
    probe(monkeypatch, error=psycopg.OperationalError(
        f'connection to "{URL}" failed: password authentication failed (password s3cretPw)'
    ))
    saver, status = make()
    with pytest.raises(ConversationStoreUnavailable) as failure:
        saver.get_tuple({"configurable": {"thread_id": "t", "checkpoint_ns": ""}})
    for reason in (status()["reason"], str(failure.value)):
        assert "password authentication failed" in reason, "the real cause, not a pool timeout"
        assert "s3cretPw" not in reason and URL not in reason
    assert status()["store"] == "unavailable"


@pytest.mark.parametrize("failure, reason", [
    ({"error": psycopg.errors.UndefinedTable('relation "checkpoint_migrations" does not exist')}, "tables_missing"),
    ({"version": None}, "migrations_behind"),
    ({"version": LATEST - 1}, "migrations_behind"),
])
def test_a_database_that_is_not_set_up_says_how_to_fix_it(monkeypatch, make, failure, reason):
    probe(monkeypatch, **failure)
    _, status = make()
    assert status()["store"] == "unavailable"
    assert status()["reason"].startswith(reason) and "checkpoint_setup" in status()["reason"]


def test_an_instance_that_starts_during_an_outage_recovers(monkeypatch, make, clock, pooled):
    down = probe(monkeypatch, error=psycopg.OperationalError("connection refused"))
    saver, status = make()
    for _ in range(3):
        with pytest.raises(ConversationStoreUnavailable), saver.conn.connection():
            pass
    assert len(down.calls) == 1, "requests right after a failure don't each wait for the database"

    probe(monkeypatch, version=LATEST)
    clock["t"] += cp.RETRY_AFTER_S
    with saver.conn.connection() as conn:
        assert conn is pooled["conn"]
    assert status() == {"store": "postgres", "reason": None}


def test_a_dropped_connection_is_checked_again_at_once(monkeypatch, make, clock, pooled):
    fake = probe(monkeypatch, version=LATEST)
    saver, _ = make()
    with pytest.raises(ConversationStoreUnavailable), saver.conn.connection():
        raise psycopg.OperationalError("server closed the connection unexpectedly")
    with saver.conn.connection():
        pass
    assert len(fake.calls) == 2


def test_after_a_pool_timeout_the_next_request_fails_at_once(monkeypatch, make, clock, pooled):
    fake = probe(monkeypatch, version=LATEST)
    saver, _ = make()
    pooled["error"] = PoolTimeout("couldn't get a connection")
    for _ in range(2):
        with pytest.raises(ConversationStoreUnavailable), saver.conn.connection():
            pass
    assert len(fake.calls) == 1


def test_errors_that_are_not_an_outage_are_left_alone(monkeypatch, make, pooled):
    probe(monkeypatch, version=LATEST)
    saver, status = make()
    with pytest.raises(psycopg.errors.UniqueViolation), saver.conn.connection():
        raise psycopg.errors.UniqueViolation("duplicate key")
    assert status()["store"] == "postgres"


def test_the_pool_is_configured_for_the_transaction_pooler(monkeypatch, make):
    fake = probe(monkeypatch, version=LATEST)
    saver, status = make()
    assert fake.calls == [], "nothing connects at import"
    status()
    probe_url, probe_kwargs = fake.calls[0]
    assert probe_url == URL
    assert probe_kwargs["connect_timeout"] == cp.CONNECT_TIMEOUT_S

    pool = saver.conn
    assert pool.conninfo == URL, "the URL is passed through untouched (percent-encoding intact)"
    assert pool.min_size == 0
    assert pool.timeout == cp.POOL_WAIT_S
    kwargs = pool.kwargs
    assert kwargs["autocommit"] is True
    assert kwargs["row_factory"] is dict_row
    assert kwargs["prepare_threshold"] is None
    assert kwargs["sslmode"] == "require"


def test_an_explicit_sslmode_in_the_url_is_respected(monkeypatch, make):
    saver, _ = make("postgresql://u:p@localhost:5432/postgres?sslmode=disable")
    assert "sslmode" not in saver.conn.kwargs


# --- /api/health -------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("status, vercel_env, expected", [
    ({"store": "memory", "reason": "not_configured"}, "production", "degraded"),
    ({"store": "unavailable", "reason": "OperationalError: timeout"}, "production", "degraded"),
    ({"store": "memory", "reason": "not_configured"}, None, "ok"),
    ({"store": "memory", "reason": "not_configured"}, "preview", "ok"),
    ({"store": "unavailable", "reason": "tables_missing: run setup"}, "preview", "degraded"),
    ({"store": "unavailable", "reason": "OperationalError: refused"}, None, "degraded"),
    ({"store": "postgres", "reason": None}, "production", "ok"),
])
async def test_health_reports_the_conversation_store(client, monkeypatch, status, vercel_env, expected):
    import src.agent as agent_module
    monkeypatch.setattr(agent_module, "checkpointer_status", lambda: status)
    if vercel_env:
        monkeypatch.setenv("VERCEL_ENV", vercel_env)
    else:
        monkeypatch.delenv("VERCEL_ENV", raising=False)

    body = (await client.get("/api/health")).json()

    assert body["status"] == expected
    assert body["checkpointer"] == status
    assert "checkpointer_error" not in body and "database_url_set" not in body


# --- python -m src.checkpoint_setup -------------------------------------------

@pytest.mark.parametrize("value", [None, ""])
def test_setup_refuses_to_run_without_a_database_url(monkeypatch, capsys, value):
    import src.checkpoint_setup as setup_cmd
    if value is None:
        monkeypatch.delenv("DATABASE_URL", raising=False)
    else:
        monkeypatch.setenv("DATABASE_URL", value)

    monkeypatch.setattr(setup_cmd, "build_pool", lambda *_: pytest.fail("nothing may connect"))
    assert setup_cmd.main() != 0
    assert "DATABASE_URL" in capsys.readouterr().err
