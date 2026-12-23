"""The Gmail adapter receives persistence instead of reaching into storage."""

from types import SimpleNamespace

import pytest


def test_refreshed_tokens_are_saved_through_the_injected_callback(monkeypatch):
    from src.services import gmail_service

    saved = []
    credentials = SimpleNamespace(
        expired=True,
        refresh_token="refresh-token",
        token="stale-token",
    )

    def refresh(_request):
        credentials.token = "fresh-token"

    credentials.refresh = refresh
    monkeypatch.setattr(gmail_service, "Credentials", lambda **_kwargs: credentials)

    gmail_service.GmailService(
        "user-1",
        "access-token",
        "refresh-token",
        lambda user_id, access, refresh: saved.append((user_id, access, refresh)),
    )

    assert saved == [("user-1", "fresh-token", "refresh-token")]


def test_send_posts_the_message_to_gmail_with_the_users_token(monkeypatch):
    import requests

    from src.services import gmail_service

    calls = []

    def request(self, method, url, data=None, headers=None, **kwargs):
        calls.append((method, url, headers["authorization"], kwargs["json"]))
        response = requests.Response()
        response.status_code = 200
        response._content = b'{"id": "m1", "threadId": "t1"}'
        return response

    monkeypatch.setattr(requests.Session, "request", request)
    result = gmail_service.GmailService("user-1", "access-token").send_email(
        "sam@clientco.com", "Reminder", "Hello", thread_id="t1")

    assert result == {"id": "m1", "threadId": "t1"}
    [(method, url, authorization, body)] = calls
    assert (method, url) == ("POST", "https://gmail.googleapis.com/gmail/v1/users/me/messages/send")
    assert authorization == "Bearer access-token"
    assert body["threadId"] == "t1" and body["raw"]


def test_a_refused_send_raises_so_it_is_never_logged_as_sent(monkeypatch):
    from src.services import gmail_service

    refused = SimpleNamespace(ok=False, status_code=403, text="insufficient scope")
    service = gmail_service.GmailService("user-1", "access-token")
    monkeypatch.setattr(service, "session", SimpleNamespace(post=lambda *_args, **_kwargs: refused))
    with pytest.raises(RuntimeError, match="403"):
        service.send_email("sam@clientco.com", "Reminder", "Hello")
