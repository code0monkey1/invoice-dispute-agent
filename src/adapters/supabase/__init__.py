"""
Supabase database layer for the Invoice Dispute Agent.

Provides Fernet-encrypted token storage and query helpers for users,
invoices, and communication history. Tables are pre-created via
supabase/schema.sql — run that once in the Supabase SQL editor.
"""

import base64
import hashlib
import json
import logging
import time
import os
import urllib.error
import urllib.parse
import urllib.request
import mimetypes
from datetime import datetime, timezone
from typing import Optional, Sequence

from cryptography.fernet import Fernet

from src.errors import Conflict, DatabaseUnavailable, InvoiceAlreadyExists

logger = logging.getLogger("invoicechaser")


# Waits before retrying a read that hit a network blip.
_READ_RETRY_DELAYS = (0.3, 1.0)
_SUPABASE_TIMEOUT_SECONDS = 20


def _supabase_rest_url(table: str, query: Optional[Sequence[tuple[str, str]]] = None) -> str:
    base_url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_KEY")
    if not base_url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_KEY must be set in environment")

    url = f"{base_url.rstrip('/')}/rest/v1/{table}"
    if query:
        url = f"{url}?{urllib.parse.urlencode(list(query), doseq=True)}"
    return url


def _send(request: urllib.request.Request, timeout: float | None = None) -> str:
    method, table = request.get_method(), urllib.parse.urlsplit(request.full_url).path.rsplit("/", 1)[-1]
    try:
        with urllib.request.urlopen(request, timeout=timeout or _SUPABASE_TIMEOUT_SECONDS) as response:
            return response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="replace")
        if exc.code >= 500 or exc.code == 429:
            raise DatabaseUnavailable(f"Supabase REST {method} {table} failed: {exc.code}") from exc
        if exc.code == 409:
            raise Conflict(f"Supabase REST {method} {table} conflict: {details}") from exc
        raise RuntimeError(f"Supabase REST {method} {table} failed: {exc.code} {details}") from exc
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        timed_out = isinstance(exc, TimeoutError) or isinstance(reason, TimeoutError)
        raise DatabaseUnavailable(f"Supabase REST {method} {table} unreachable: {exc}", retryable=not timed_out) from exc


def _supabase_rest_request(
    method: str,
    table: str,
    *,
    query: Optional[Sequence[tuple[str, str]]] = None,
    payload: Optional[dict | list] = None,
    prefer: Optional[str] = None,
    timeout: Optional[float] = None,
):
    key = os.environ.get("SUPABASE_KEY")
    if not key:
        raise RuntimeError("SUPABASE_KEY must be set in environment")

    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if prefer:
        headers["Prefer"] = prefer

    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        _supabase_rest_url(table, query),
        data=data,
        headers=headers,
        method=method,
    )

    # Reads are retried on network blips. Writes are not: one that timed out
    # may still have landed, and repeating it could duplicate a record.
    delays = _READ_RETRY_DELAYS if method == "GET" else ()
    for attempt in range(len(delays) + 1):
        try:
            raw = _send(request, timeout)
            break
        except DatabaseUnavailable as exc:
            if attempt == len(delays) or not exc.retryable:
                raise
            time.sleep(delays[attempt])

    if not raw:
        return None
    return json.loads(raw)


# ---------------------------------------------------------------------------
# Token encryption
# ---------------------------------------------------------------------------

def _get_fernet() -> Fernet:
    """Return a Fernet instance whose key is derived from SECRET_KEY."""
    secret = os.environ.get("SECRET_KEY", "default-insecure-secret-key-change-me")
    key_bytes = hashlib.sha256(secret.encode()).digest()
    fernet_key = base64.urlsafe_b64encode(key_bytes)
    return Fernet(fernet_key)


def encrypt_token(token: str) -> str:
    """Encrypt *token* and return the result as a UTF-8 string."""
    return _get_fernet().encrypt(token.encode()).decode()


def decrypt_token(encrypted: str) -> str:
    """Decrypt an encrypted token string and return the plaintext."""
    return _get_fernet().decrypt(encrypted.encode()).decode()


# ---------------------------------------------------------------------------
# User helpers
# ---------------------------------------------------------------------------

def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def upsert_user(
    user_id: str,
    email: str,
    name: Optional[str],
    picture: Optional[str],
    access_token: Optional[str],
    refresh_token: Optional[str],
) -> dict:
    """Insert or update a user record. Tokens are Fernet-encrypted before storage.

    Pass ``None`` tokens for a plain sign-in: an existing Gmail connection is
    kept rather than overwritten.
    """
    data = {
        "id": user_id,
        "email": email,
        "name": name,
        "picture": picture,
    }
    if access_token and refresh_token:
        data.update({
            "gmail_access_token": encrypt_token(access_token),
            "gmail_refresh_token": encrypt_token(refresh_token),
            "gmail_connected_at": _now(),
        })
    _supabase_rest_request(
        "POST",
        "users",
        query=[("on_conflict", "id")],
        payload=data,
        prefer="resolution=merge-duplicates",
    )
    return get_user(user_id)


def get_user(user_id: str) -> Optional[dict]:
    """Return the user row for *user_id* as a ``dict``, or ``None``."""
    rows = _supabase_rest_request(
        "GET",
        "users",
        query=[("select", "*"), ("id", f"eq.{user_id}")],
    ) or []
    return rows[0] if rows else None


def get_user_gmail_tokens(user_id: str) -> Optional[tuple[str, str]]:
    """
    Return ``(access_token, refresh_token)`` for *user_id* with tokens
    decrypted, or ``None`` if the user does not exist or has no tokens.
    """
    user = get_user(user_id)
    if not user:
        return None
    enc_access = user.get("gmail_access_token")
    enc_refresh = user.get("gmail_refresh_token")
    if not enc_access or not enc_refresh:
        return None
    return decrypt_token(enc_access), decrypt_token(enc_refresh)


def update_user_gmail_tokens(
    user_id: str,
    access_token: str,
    refresh_token: Optional[str] = None,
) -> None:
    """Update the stored Gmail tokens for *user_id*."""
    updates: dict = {
        "gmail_access_token": encrypt_token(access_token),
        "gmail_connected_at": _now(),
    }
    if refresh_token is not None:
        updates["gmail_refresh_token"] = encrypt_token(refresh_token)
    _supabase_rest_request(
        "PATCH",
        "users",
        query=[("id", f"eq.{user_id}")],
        payload=updates,
    )


def update_user_sender_profile(user_id: str, profile: dict) -> dict:
    """Replace the user's sender_profile JSONB column and return the merged result."""
    _supabase_rest_request(
        "PATCH",
        "users",
        query=[("id", f"eq.{user_id}")],
        payload={"sender_profile": profile},
    )
    user = get_user(user_id) or {}
    return user.get("sender_profile") or {}


# ---------------------------------------------------------------------------
# Guest user helpers (per-session anonymous identity)
# ---------------------------------------------------------------------------

def ensure_guest_user(guest_id: str) -> dict:
    """Insert a lightweight guest user row if missing; return it.

    Guest rows have ``is_guest = True`` and ``email = NULL``. They exist solely
    to satisfy the ``invoices.user_id`` FK for unauthenticated invoices.
    """
    existing = get_user(guest_id)
    if existing:
        return existing
    _supabase_rest_request(
        "POST",
        "users",
        query=[("on_conflict", "id")],
        payload={
            "id": guest_id,
            "email": None,
            "name": "Guest",
            "is_guest": True,
        },
        prefer="resolution=merge-duplicates",
    )
    return get_user(guest_id) or {"id": guest_id, "is_guest": True}


def migrate_guest_to_user(guest_id: str, real_user_id: str) -> None:
    """Reassign a guest's invoices + communications to a real user, then delete the guest row.

    No-op if guest_id == real_user_id or the guest has no data.
    """
    if not guest_id or guest_id == real_user_id:
        return

    # Reassign invoices
    _supabase_rest_request(
        "PATCH",
        "invoices",
        query=[("user_id", f"eq.{guest_id}")],
        payload={"user_id": real_user_id},
    )
    # Reassign communications
    _supabase_rest_request(
        "PATCH",
        "communication_history",
        query=[("user_id", f"eq.{guest_id}")],
        payload={"user_id": real_user_id},
    )

    # Reassign agent traces. Optional data: if the trace table is missing or
    # down, signing in must still work, so this failure is logged, not raised.
    try:
        _supabase_rest_request(
            "PATCH",
            "agent_runs",
            query=[("user_id", f"eq.{guest_id}")],
            payload={"user_id": real_user_id},
        )
    except RuntimeError as exc:
        logger.warning("Could not move agent traces from %s to %s: %s", guest_id, real_user_id, exc)

    # Delete the guest user row (only if it was a per-session guest, not the legacy shared one)
    if guest_id != "guest":
        try:
            _supabase_rest_request(
                "DELETE",
                "users",
                query=[("id", f"eq.{guest_id}"), ("is_guest", "eq.true")],
            )
        except Exception:
            # Best-effort cleanup; leaving a stray guest row is harmless.
            pass


# ---------------------------------------------------------------------------
# Invoice helpers
# ---------------------------------------------------------------------------

def create_invoice(
    invoice_id: str,
    user_id: str,
    client_name: str,
    client_email: str,
    invoice_amount: float,
    days_overdue: int,
    jurisdiction: Optional[str],
    *,
    amount_paid: float = 0,
    status: str = "active",
    invoice_file_path: Optional[str] = None,
    invoice_file_name: Optional[str] = None,
    invoice_file_mime: Optional[str] = None,
    invoice_file_size: Optional[int] = None,
    due_date: Optional[str] = None,
) -> dict:
    """Insert a new invoice row and return it as a ``dict``."""
    now = _now()
    amount_paid = max(0, min(float(invoice_amount), float(amount_paid or 0)))
    if amount_paid >= float(invoice_amount):
        status = "paid"
    data = {
        "id": invoice_id,
        "user_id": user_id,
        "client_name": client_name,
        "client_email": client_email,
        "invoice_amount": invoice_amount,
        "amount_paid": amount_paid,
        "days_overdue": days_overdue,
        "jurisdiction": jurisdiction,
        "status": status,
        "invoice_file_path": invoice_file_path,
        "invoice_file_name": invoice_file_name,
        "invoice_file_mime": invoice_file_mime,
        "invoice_file_size": invoice_file_size,
        "created_at": now,
        "updated_at": now,
    }
    if due_date:
        data["due_date"] = due_date
    try:
        _supabase_rest_request("POST", "invoices", payload=data)
    except Conflict as exc:
        # PostgREST answers 409 for foreign-key errors (23503) too; only a
        # duplicate key (23505) means the invoice already exists.
        if "23505" in str(exc) or "duplicate key" in str(exc):
            raise InvoiceAlreadyExists(invoice_id) from exc
        raise
    return get_invoice(invoice_id)


def get_invoice(invoice_id: str) -> Optional[dict]:
    """Return the invoice row for *invoice_id* as a ``dict``, or ``None``."""
    rows = _supabase_rest_request(
        "GET",
        "invoices",
        query=[("select", "*"), ("id", f"eq.{invoice_id}")],
    ) or []
    return rows[0] if rows else None


def get_invoice_by_reply_token(reply_token: str) -> Optional[dict]:
    """Return the invoice whose Reply-To tracking token is *reply_token*, or ``None``."""
    rows = _supabase_rest_request(
        "GET",
        "invoices",
        query=[("select", "*"), ("reply_token", f"eq.{reply_token}")],
    ) or []
    return rows[0] if rows else None


def get_invoices_by_user(user_id: str) -> list[dict]:
    """Return all invoices belonging to *user_id*, newest first."""
    return _supabase_rest_request(
        "GET",
        "invoices",
        query=[("select", "*"), ("user_id", f"eq.{user_id}"), ("order", "created_at.desc")],
    ) or []


def get_promises_between(start: str, end: str) -> list[dict]:
    """Every user's pending invoices promised for *start* or later and before *end* (YYYY-MM-DD), newest promise first."""
    return _supabase_rest_request(
        "GET",
        "invoices",
        query=[("select", "*"), ("status", "eq.pending"),
               ("follow_up_date", f"gte.{start}"), ("follow_up_date", f"lt.{end}"),
               ("order", "follow_up_date.desc")],
    ) or []


def update_invoice(invoice_id: str, *, only_if_unpaid: bool = False, **kwargs) -> Optional[dict]:
    """
    Update arbitrary columns on an invoice row.

    Always bumps ``updated_at`` to the current timestamp.
    With *only_if_unpaid*, a settled invoice is left alone. The condition is
    part of the update itself, so it holds against a concurrent settle.
    Returns the updated row as a ``dict``, or ``None`` if not found.
    """
    if not kwargs:
        return get_invoice(invoice_id)

    updates = {k: v for k, v in kwargs.items() if k != "updated_at"}
    if "amount_paid" in updates:
        invoice = get_invoice(invoice_id)
        invoice_amount = float((invoice or {}).get("invoice_amount", 0) or 0)
        updates["amount_paid"] = max(0, min(invoice_amount, float(updates["amount_paid"] or 0)))
        if updates["amount_paid"] >= invoice_amount and invoice_amount > 0:
            updates["status"] = "paid"
    updates["updated_at"] = _now()

    query = [("id", f"eq.{invoice_id}")]
    if only_if_unpaid:
        query.append(("status", "neq.paid"))
    _supabase_rest_request("PATCH", "invoices", query=query, payload=updates)
    return get_invoice(invoice_id)


def mark_invoice_settled(invoice_id: str) -> bool:
    """Set an invoice to paid unless it already is. Returns True only for the call that changed it.

    The status condition is part of the update itself, so two requests at once
    can't both report the change.
    """
    rows = _supabase_rest_request(
        "PATCH",
        "invoices",
        query=[("id", f"eq.{invoice_id}"), ("status", "neq.paid")],
        payload={"status": "paid", "updated_at": _now()},
        prefer="return=representation",
    )
    return bool(rows)


def mark_invoice_reopened(invoice_id: str, status: str) -> bool:
    """Take an invoice out of paid. Returns True only for the call that changed it."""
    rows = _supabase_rest_request(
        "PATCH",
        "invoices",
        query=[("id", f"eq.{invoice_id}"), ("status", "eq.paid")],
        payload={"status": status, "updated_at": _now()},
        prefer="return=representation",
    )
    return bool(rows)


# ---------------------------------------------------------------------------
# Payment proofs (src/usecases/payment_proofs.py)
# ---------------------------------------------------------------------------

def add_payment_proof(**fields) -> dict:
    row = {**fields, "created_at": _now(), "decided_at": None}
    rows = _supabase_rest_request("POST", "payment_proofs", payload=row, prefer="return=representation")
    return rows[0]


def get_payment_proof(proof_id: str) -> Optional[dict]:
    rows = _supabase_rest_request("GET", "payment_proofs", query=[("select", "*"), ("id", f"eq.{proof_id}")]) or []
    return rows[0] if rows else None


def list_payment_proofs(invoice_id: str) -> list[dict]:
    """An invoice's proofs, newest first."""
    return _supabase_rest_request("GET", "payment_proofs", query=[
        ("select", "*"), ("invoice_id", f"eq.{invoice_id}"), ("order", "created_at.desc")]) or []


def list_user_payment_proofs(user_id: str) -> list[dict]:
    """What is needed to spot a receipt used twice across one owner's invoices."""
    return _supabase_rest_request("GET", "payment_proofs", query=[
        ("select", "id,invoice_id,email_id,status,verdict,reference_key,files"),
        ("user_id", f"eq.{user_id}"), ("order", "created_at.desc"), ("limit", "1000")]) or []


def invoices_with_waiting_proof(invoice_ids: list[str]) -> set[str]:
    found: set[str] = set()
    for start in range(0, len(invoice_ids), 50):
        chunk = ",".join(f'"{invoice_id}"' for invoice_id in invoice_ids[start:start + 50])
        rows = _supabase_rest_request("GET", "payment_proofs", query=[
            ("select", "invoice_id"), ("invoice_id", f"in.({chunk})"), ("status", "eq.waiting")]) or []
        found.update(row["invoice_id"] for row in rows)
    return found


def decide_payment_proof(proof_id: str, from_status: str, to_status: str) -> bool:
    """Move a proof between statuses. True only for the call that changed it."""
    rows = _supabase_rest_request(
        "PATCH", "payment_proofs",
        query=[("id", f"eq.{proof_id}"), ("status", f"eq.{from_status}")],
        payload={"status": to_status, "decided_at": None if to_status == "waiting" else _now()},
        prefer="return=representation",
    )
    return bool(rows)


def upload_invoice_file(
    bucket: str,
    path: str,
    content: bytes,
    content_type: Optional[str] = None,
) -> str:
    """Upload an invoice file to Supabase Storage and return its object path."""
    key = os.environ.get("SUPABASE_KEY")
    base_url = os.environ.get("SUPABASE_URL")
    if not base_url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_KEY must be set in environment")

    encoded_path = "/".join(urllib.parse.quote(part, safe="") for part in path.split("/"))
    url = f"{base_url.rstrip('/')}/storage/v1/object/{bucket}/{encoded_path}"
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": content_type or mimetypes.guess_type(path)[0] or "application/octet-stream",
        "x-upsert": "false",
    }
    request = urllib.request.Request(url, data=content, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=_SUPABASE_TIMEOUT_SECONDS) as response:
            response.read()
    except urllib.error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Supabase Storage upload failed: {exc.code} {details}") from exc
    return path


def sign_invoice_file(bucket: str, path: str, expires_in: int) -> str:
    """A link to a private file that stops working after *expires_in* seconds."""
    key = os.environ.get("SUPABASE_KEY")
    base_url = os.environ.get("SUPABASE_URL")
    if not base_url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_KEY must be set in environment")

    storage = f"{base_url.rstrip('/')}/storage/v1"
    encoded_path = "/".join(urllib.parse.quote(part, safe="") for part in path.split("/"))
    request = urllib.request.Request(
        f"{storage}/object/sign/{bucket}/{encoded_path}",
        data=json.dumps({"expiresIn": expires_in}).encode(),
        headers={"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    return storage + json.loads(_send(request))["signedURL"]


def download_invoice_file(bucket: str, path: str) -> bytes:
    """Download a private invoice file from Supabase Storage."""
    key = os.environ.get("SUPABASE_KEY")
    base_url = os.environ.get("SUPABASE_URL")
    if not base_url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_KEY must be set in environment")

    encoded_path = "/".join(urllib.parse.quote(part, safe="") for part in path.split("/"))
    url = f"{base_url.rstrip('/')}/storage/v1/object/{bucket}/{encoded_path}"
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
    }
    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=_SUPABASE_TIMEOUT_SECONDS) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Supabase Storage download failed: {exc.code} {details}") from exc


# ---------------------------------------------------------------------------
# Communication history helpers
# ---------------------------------------------------------------------------

def add_communication(
    invoice_id: str,
    comm_type: str,
    subject: Optional[str],
    content: Optional[str],
    direction: str = "outbound",
    user_id: Optional[str] = None,
) -> dict:
    """
    Append a communication record and return it as a ``dict``.

    *comm_type* is a free-form string (e.g. ``"email"``, ``"client_reply"``).
    *direction* is ``"outbound"``, ``"inbound"`` or ``"internal"`` (an event like settling).

    *user_id* is the owner of the invoice. If omitted, it's derived from the
    invoice row — required for per-user scoping and future RLS.
    """
    if user_id is None:
        invoice = get_invoice(invoice_id)
        user_id = (invoice or {}).get("user_id")

    data = {
        "invoice_id": invoice_id,
        "user_id": user_id,
        "type": comm_type,
        "subject": subject,
        "content": content,
        "direction": direction,
        "timestamp": _now(),
    }
    rows = _supabase_rest_request(
        "POST",
        "communication_history",
        payload=data,
        prefer="return=representation",
    ) or []
    return rows[0]


def get_communications_for(invoice_ids: list[str]) -> dict[str, list[dict]]:
    """Return communications for many invoices in as few calls as possible.

    One REST call per 50 invoices instead of one per invoice. The result maps
    every requested id (even those with no records) to its records, oldest first.
    """
    grouped: dict[str, list[dict]] = {invoice_id: [] for invoice_id in invoice_ids}
    ids = list(grouped)
    for start in range(0, len(ids), 50):
        chunk = ",".join(f'"{invoice_id}"' for invoice_id in ids[start:start + 50])
        rows = _supabase_rest_request(
            "GET",
            "communication_history",
            query=[("select", "*"), ("invoice_id", f"in.({chunk})"), ("order", "timestamp.asc")],
        ) or []
        for row in rows:
            grouped.setdefault(row.get("invoice_id"), []).append(row)
    return grouped


def get_communications(invoice_id: str) -> list[dict]:
    """Return all communication records for *invoice_id*, oldest first."""
    return _supabase_rest_request(
        "GET",
        "communication_history",
        query=[("select", "*"), ("invoice_id", f"eq.{invoice_id}"), ("order", "timestamp.asc")],
    ) or []


# ---------------------------------------------------------------------------
# Agent traces (written by src.observability.tracer, read by the trace viewer)
# ---------------------------------------------------------------------------

TRACE_RUNS_MAX_LIMIT = 50
# Trace writes happen after a request's real work, inside the 60 s serverless
# limit, so they get a short timeout: a slow database drops the trace, not the request.
TRACE_WRITE_TIMEOUT_SECONDS = 3


def insert_agent_run(row: dict) -> None:
    _supabase_rest_request("POST", "agent_runs", payload=row, prefer="return=minimal",
                           timeout=TRACE_WRITE_TIMEOUT_SECONDS)


def insert_trace_steps(steps: list[dict]) -> None:
    """All of a run's steps in one request."""
    if steps:
        _supabase_rest_request("POST", "agent_trace_steps", payload=steps, prefer="return=minimal",
                               timeout=TRACE_WRITE_TIMEOUT_SECONDS)


def list_agent_runs(invoice_id: str, limit: int = 20, before: Optional[str] = None) -> list[dict]:
    """An invoice's runs, newest first. *before* is a started_at cursor for the next page."""
    query = [
        ("invoice_id", f"eq.{invoice_id}"),
        ("order", "started_at.desc"),
        ("limit", str(max(1, min(int(limit), TRACE_RUNS_MAX_LIMIT)))),
    ]
    if before:
        query.append(("started_at", f"lt.{before}"))
    return _supabase_rest_request("GET", "agent_runs", query=query) or []


def get_trace_steps(run_ids: list[str]) -> dict[str, list[dict]]:
    """Steps for several runs in one query, grouped by run and in order."""
    grouped: dict[str, list[dict]] = {run_id: [] for run_id in run_ids}
    if not run_ids:
        return grouped
    rows = _supabase_rest_request(
        "GET",
        "agent_trace_steps",
        query=[("run_id", f"in.({','.join(run_ids)})"), ("order", "seq.asc")],
    ) or []
    for row in rows:
        grouped.setdefault(row["run_id"], []).append(row)
    for steps in grouped.values():
        steps.sort(key=lambda s: s.get("seq") or 0)
    return grouped


def get_agent_run(run_id: str) -> Optional[dict]:
    rows = _supabase_rest_request("GET", "agent_runs", query=[("id", f"eq.{run_id}")]) or []
    return rows[0] if rows else None


# ---------------------------------------------------------------------------
# Conversation summaries: generated explicitly on invoice open, never on writes.
# ---------------------------------------------------------------------------

SUMMARY_STORE_TIMEOUT_SECONDS = 3


def get_invoice_summary(invoice_id: str) -> Optional[dict]:
    rows = _supabase_rest_request(
        "GET", "invoice_conversation_summaries",
        query=[("invoice_id", f"eq.{invoice_id}"), ("select", "*")],
        timeout=SUMMARY_STORE_TIMEOUT_SECONDS,
    ) or []
    return rows[0] if rows else None


def _summary_rpc(name: str, payload: dict):
    return _supabase_rest_request(
        "POST", f"rpc/{name}", payload=payload, timeout=SUMMARY_STORE_TIMEOUT_SECONDS,
    )


def claim_invoice_summary(invoice_id: str, version: str, token: str) -> Optional[dict]:
    rows = _summary_rpc("claim_invoice_summary", {
        "p_invoice_id": invoice_id, "p_version": version, "p_token": token,
    }) or []
    return rows[0] if rows else None


def publish_invoice_summary(invoice_id: str, token: str, version: str, summary: str) -> bool:
    return bool(_summary_rpc("publish_invoice_summary", {
        "p_invoice_id": invoice_id, "p_token": token, "p_version": version, "p_summary": summary,
    }))


def progress_invoice_summary(invoice_id: str, token: str, version: str, progress: dict) -> bool:
    return bool(_summary_rpc("progress_invoice_summary", {
        "p_invoice_id": invoice_id, "p_token": token, "p_version": version, "p_progress": progress,
    }))


def release_invoice_summary(invoice_id: str, token: str, error: Optional[str] = None) -> bool:
    return bool(_summary_rpc("release_invoice_summary", {
        "p_invoice_id": invoice_id, "p_token": token, "p_error": error,
    }))


def get_last_outbound_delivery(invoice_id: str, kind: str) -> Optional[dict]:
    """Compact successful-delivery metadata; no email bodies for review cards."""
    rows = _supabase_rest_request('GET', 'communication_history', query=[
        ('invoice_id', f'eq.{invoice_id}'), ('direction', 'eq.outbound'),
        ('type', f'eq.{kind}'), ('select', 'type,timestamp'),
        ('order', 'timestamp.desc,id.desc'), ('limit', '1'),
    ], timeout=SUMMARY_STORE_TIMEOUT_SECONDS) or []
    return rows[0] if rows else None


def get_summary_communications(invoice_id: str) -> list[dict]:
    """Read every retained record, beyond PostgREST's per-request row limit."""
    rows = []
    page_size = 1000
    while True:
        page = _supabase_rest_request(
            "GET", "communication_history",
            query=[("select", "*"), ("invoice_id", f"eq.{invoice_id}"),
                   ("order", "timestamp.asc,id.asc"), ("limit", str(page_size)), ("offset", str(len(rows)))],
            timeout=SUMMARY_STORE_TIMEOUT_SECONDS,
        ) or []
        rows.extend(page)
        if len(page) < page_size:
            return rows


COMMUNICATION_LOG_LIMIT = 50


def get_communication_log(invoice_id: str) -> dict:
    """The newest emails' headers, oldest first, for the summary-first page; never retrieve bodies."""
    def read(*extra):
        return _supabase_rest_request(
            "GET", "communication_history",
            query=[("invoice_id", f"eq.{invoice_id}"), *extra], timeout=SUMMARY_STORE_TIMEOUT_SECONDS) or []

    newest = read(("select", "id,type,subject,direction,timestamp"),
                  ("order", "timestamp.desc,id.desc"), ("limit", str(COMMUNICATION_LOG_LIMIT)))
    has_outbound = any(row.get("direction") == "outbound" for row in newest)
    if not has_outbound and len(newest) == COMMUNICATION_LOG_LIMIT:
        has_outbound = bool(read(("select", "id"), ("direction", "eq.outbound"), ("limit", "1")))
    return {"entries": newest[::-1], "has_outbound": has_outbound}


def get_communication_overviews(invoice_ids: list[str]) -> dict[str, dict]:
    if not invoice_ids:
        return {}
    rows = _supabase_rest_request('POST', 'rpc/invoice_communication_overviews',
        payload={'p_invoice_ids': invoice_ids}, timeout=SUMMARY_STORE_TIMEOUT_SECONDS) or []
    return {row['invoice_id']: row for row in rows}
