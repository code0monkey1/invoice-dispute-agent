"""Where the agent keeps each invoice's conversation (LangGraph checkpoints).

Postgres when DATABASE_URL is set, so chats and pending approvals survive
restarts and are shared by every server instance. If Postgres can't be used,
reads and writes raise ConversationStoreUnavailable and the next request tries
again: conversations never move to memory, where a restart would lose them.
Memory is only for local runs and previews with no DATABASE_URL.

DATABASE_URL is Supabase's transaction pooler (port 6543), logged in as the
dedicated `langgraph_checkpointer` role (supabase/schema.sql). Tables are
created once with `python -m src.checkpoint_setup`, never at import.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from contextlib import contextmanager

import psycopg
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from src.ports import ConversationStoreUnavailable

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_S = 5   # one connection attempt (each check and reconnect)
POOL_WAIT_S = 10        # how long a request waits for a pooled connection
RETRY_AFTER_S = 5       # after a failed attempt, fail at once for this long instead of waiting again
TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes", "checkpoint_migrations")
LATEST_MIGRATION = len(PostgresSaver.MIGRATIONS) - 1
SETUP_HINT = "run python -m src.checkpoint_setup"


def connection_kwargs(url: str) -> dict:
    """Connection settings for PostgresSaver behind Supabase's transaction pooler.

    - autocommit: PostgresSaver never commits, so without it nothing is saved.
    - prepare_threshold=None: the transaction pooler can't keep prepared statements.
    - row_factory=dict_row: what PostgresSaver expects (as in its from_conn_string).
    """
    kwargs = {"autocommit": True, "row_factory": dict_row, "prepare_threshold": None,
              "connect_timeout": CONNECT_TIMEOUT_S}
    if "sslmode" not in conninfo_to_dict(url):
        kwargs["sslmode"] = "require"
    return kwargs


class StorePool(ConnectionPool):
    """The connection pool PostgresSaver uses, which notices an outage and recovers from it.

    Before the first use, and again after any failure, one direct connection
    checks the database is reachable and set up, so the reason is the real one
    (a bad password, missing tables) and not a pool timeout.
    """

    def __init__(self, url: str, **options):
        self._url = url
        self._gate = threading.Lock()
        self._ready = False
        self._reason: str | None = None
        self._checked_at = float("-inf")
        super().__init__(url, **options)

    def _probe_database(self) -> None:
        """Check the database, at most once per RETRY_AFTER_S. The caller holds the gate."""
        if time.monotonic() - self._checked_at < RETRY_AFTER_S:
            return
        try:
            problem = _schema_problem(self._url)
        except Exception as e:
            problem = _redacted(e, self._url)
        if problem:
            logger.error("Conversation store unavailable: %s", problem)
        self._ready, self._reason = problem is None, problem
        self._checked_at = time.monotonic()

    def _note_failure(self, error: Exception) -> None:
        reason = _redacted(error, self._url)
        logger.error("Conversation store failed: %s", reason)
        with self._gate:
            self._ready, self._reason = False, reason
            # A dropped connection may be a blip, so check again at once. A pool
            # timeout already waited for the database: don't make the next request wait too.
            self._checked_at = time.monotonic() if isinstance(error, PoolTimeout) else float("-inf")

    def status(self) -> dict:
        with self._gate:
            self._probe_database()
            if self._ready:
                return {"store": "postgres", "reason": None}
            return {"store": "unavailable", "reason": self._reason}

    @contextmanager
    def connection(self, timeout: float | None = None):
        with self._gate:
            if not self._ready:
                self._probe_database()
            if not self._ready:
                raise ConversationStoreUnavailable(self._reason)
        try:
            with super().connection(timeout) as conn:
                yield conn
        except (psycopg.OperationalError, psycopg.InterfaceError) as e:
            self._note_failure(e)
            raise ConversationStoreUnavailable(_redacted(e, self._url)) from e


def build_pool(url: str, pool_class: type[ConnectionPool] = StorePool) -> ConnectionPool:
    """check_connection replaces a connection the pooler closed while we were idle;
    min_size=0 keeps nothing open on an idle instance. PostgresSaver uses one
    connection at a time (it holds its own lock), so a small pool is enough."""
    return pool_class(
        url,
        min_size=0,
        max_size=2,
        max_idle=60,
        timeout=POOL_WAIT_S,
        check=ConnectionPool.check_connection,
        kwargs=connection_kwargs(url),
        open=True,
    )


def _connect(url: str, **kwargs):
    return psycopg.connect(url, **kwargs)


def _schema_problem(url: str) -> str | None:
    """None when the tables exist at the installed library's migration version."""
    with _connect(url, **connection_kwargs(url)) as conn:
        try:
            row = conn.execute("SELECT max(v) AS v FROM checkpoint_migrations").fetchone()
        except psycopg.errors.UndefinedTable:
            return f"tables_missing: {SETUP_HINT}"
    version = row["v"] if row else None
    if version is None or version < LATEST_MIGRATION:
        return f"migrations_behind: tables at {version}, library needs {LATEST_MIGRATION}; {SETUP_HINT}"
    return None


def _redacted(error: Exception, url: str) -> str:
    message = str(error)
    secrets = [url]
    try:
        password = conninfo_to_dict(url).get("password")
        if password:
            secrets.append(password)
    except Exception:
        pass
    for secret in secrets:
        message = message.replace(secret, "***")
    return f"{type(error).__name__}: {message}".strip()[:300]


class UnconfiguredStore(MemorySaver):
    """Production without DATABASE_URL: refuse conversations rather than lose them."""

    def _refuse(self, *args, **kwargs):
        raise ConversationStoreUnavailable("not_configured")

    get_tuple = list = put = put_writes = delete_thread = _refuse


def make_checkpointer(url: str | None):
    """Return (saver, status). status() is {"store": "postgres"|"unavailable"|"memory", "reason": str|None}.

    Nothing connects here: the database is checked on first use, so an instance
    that starts during an outage works as soon as the outage ends.
    """
    url = (url or "").strip()
    if url:
        pool = build_pool(url)
        return PostgresSaver(pool), pool.status
    if os.getenv("VERCEL_ENV") == "production":
        logger.error("Conversation store unavailable: DATABASE_URL is not set")
        return UnconfiguredStore(), lambda: {"store": "unavailable", "reason": "not_configured"}
    return MemorySaver(), lambda: {"store": "memory", "reason": "not_configured"}
