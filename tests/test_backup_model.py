"""When Groq can't answer, the backup AI service does (src/models.py).

Both services are real local HTTP servers here, so the real clients build and
parse every request.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver

from src import models
from src.agent import build_agent
from src.state import FreelancerContext

MODEL = "openai/gpt-oss-120b"
DRAFT = {"id": "call_1", "type": "function",
         "function": {"name": "draft_polite_reminder", "arguments": "{}"}}


class FakeService:
    """Answers with (status, body) from `replies`, repeating the last one."""

    def __init__(self):
        self.replies, self.requests = [], []
        service = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                service.requests.append(SimpleNamespace(path=self.path, body=body, auth=self.headers["Authorization"]))
                status, reply = service.replies.pop(0) if len(service.replies) > 1 else service.replies[0]
                data = json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self):
        self._server.shutdown()
        self._server.server_close()


def answer(text="ok", tool_calls=None):
    message = {"role": "assistant", "content": text, **({"tool_calls": tool_calls} if tool_calls else {})}
    return 200, {"id": "1", "object": "chat.completion", "created": 1, "model": "m",
                 "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
                 "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}}


def error(status, code):
    return status, {"error": {"message": code, "type": code, "code": code}}


QUOTA = error(429, "rate_limit_exceeded")


@pytest.fixture
def services(monkeypatch):
    import src.adapters.cloudflare_ai as cloudflare
    groq, backup = FakeService(), FakeService()
    monkeypatch.setenv("GROQ_API_BASE", groq.url)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acct")
    monkeypatch.setenv("CLOUDFLARE_AI_TOKEN", "backup-token")
    monkeypatch.setattr(cloudflare, "BASE_URL", backup.url + "/{account}/ai/v1")
    backup.replies = [answer("from backup")]
    yield SimpleNamespace(groq=groq, backup=backup)
    groq.close()
    backup.close()


def ask(name=MODEL):
    return models.ask_model(name, lambda model: model.invoke("hi"), temperature=0).content


@pytest.mark.parametrize("reply", [
    QUOTA, error(500, "internal"), error(503, "over_capacity"), error(401, "invalid_api_key"),
    error(403, "forbidden"), error(400, "organization_restricted"), error(400, "model_decommissioned"),
])
def test_the_backup_answers_when_groq_is_unavailable(services, reply):
    services.groq.replies = [reply]
    assert ask() == "from backup"
    assert len(services.groq.requests) == 1  # no waiting on Groq first
    sent = services.backup.requests[0]
    assert sent.path == "/acct/ai/v1/chat/completions"
    assert sent.auth == "Bearer backup-token"
    assert sent.body["model"] == "@cf/openai/gpt-oss-120b"


def test_the_backup_answers_when_groq_cannot_be_reached(services, monkeypatch):
    monkeypatch.setenv("GROQ_API_BASE", "http://127.0.0.1:9")  # nothing listens here
    assert ask() == "from backup"


def test_line_breaks_around_a_pasted_secret_are_ignored(services, monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", " acct\n")
    monkeypatch.setenv("CLOUDFLARE_AI_TOKEN", "backup-token\r\n")
    services.groq.replies = [QUOTA]
    assert ask() == "from backup"
    assert services.backup.requests[0].path == "/acct/ai/v1/chat/completions"
    assert services.backup.requests[0].auth == "Bearer backup-token"


@pytest.mark.parametrize("options,limit", [({}, 4096), ({"max_tokens": 2000}, 2000)])
def test_the_backup_is_told_how_long_a_reply_may_be(services, options, limit):
    """Its own default of 256 tokens, reasoning included, cuts replies short."""
    services.groq.replies = [QUOTA]
    models.ask_model(MODEL, lambda model: model.invoke("hi"), **options)
    assert services.backup.requests[0].body["max_tokens"] == limit
    assert "max_completion_tokens" not in services.backup.requests[0].body


def test_the_backup_is_not_used_while_groq_works(services):
    services.groq.replies = [answer("from groq")]
    assert ask() == "from groq"
    assert services.backup.requests == []


def test_a_bad_request_is_not_hidden_by_the_backup(services):
    services.groq.replies = [error(400, "tool_use_failed")]
    with pytest.raises(Exception, match="tool_use_failed"):
        ask()
    assert services.backup.requests == []


@pytest.mark.parametrize("missing", ["CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_AI_TOKEN"])
def test_without_both_settings_there_is_no_backup(services, monkeypatch, missing):
    monkeypatch.setenv(missing, "")
    assert models.backup_model(MODEL) is None
    services.groq.replies = [QUOTA]
    with pytest.raises(Exception, match="rate_limit_exceeded"):
        models.ask_model(MODEL, lambda model: model.invoke("hi"), max_retries=0)


def test_a_model_the_backup_does_not_serve_has_no_backup(services):
    assert models.backup_model("qwen/qwen3.8-27b") is None


def test_the_agent_keeps_its_tools_and_approval_on_the_backup(services):
    from src.agent import GROQ_MODEL
    from tests.fakes import FakeDB
    services.groq.replies = [QUOTA]
    services.backup.replies = [answer(None, [DRAFT])]
    agent = build_agent(models.groq_model(GROQ_MODEL), MemorySaver(), models.backup_model(GROQ_MODEL))
    config = {"configurable": {"thread_id": "invoice-1"}}
    state = {"messages": [HumanMessage("Send a reminder")], "escalation_level": 1, "invoice_id": "INV-1",
             "client_name": "Acme", "client_email": "a@example.com", "invoice_amount": 100.0, "days_overdue": 5}
    agent.invoke(state, config=config, context=FreelancerContext(freelancer_name="Sam"))

    offered = lambda request: {t["function"]["name"] for t in request.body["tools"]}  # noqa: E731
    assert offered(services.backup.requests[0]) == offered(services.groq.requests[0])
    assert "draft_final_notice" not in offered(services.backup.requests[0])  # still gated by level
    snapshot = agent.get_state(config)
    assert snapshot.next  # waiting for approval, nothing sent
    assert isinstance(snapshot.values["messages"][-1], AIMessage)


def test_text_beside_a_tool_call_is_never_null(services):
    history = [HumanMessage("hi"),
               AIMessage("", tool_calls=[{"name": "check", "args": {}, "id": "1"}]),
               ToolMessage("done", tool_call_id="1")]
    models.backup_model(MODEL).invoke(history)
    assert services.backup.requests[0].body["messages"][1]["content"] == ""


def test_the_invoice_reader_works_on_the_backup(services):
    from src.invoice_parser import _llm_parse
    services.groq.replies = [QUOTA]
    fields = json.dumps({"invoice_id": "INV-9", "client_name": "Acme", "invoice_amount": 250})
    services.backup.replies = [answer(None, [{"id": "1", "type": "function",
                                              "function": {"name": "ParsedInvoice", "arguments": fields}}])]
    assert _llm_parse("Invoice INV-9").invoice_amount == 250


@pytest.mark.asyncio
async def test_the_eval_uses_the_backup_and_counts_its_calls(services):
    from evals.cases import load_cases
    from evals.checks import evaluate
    from evals.harness import EvalHarness
    services.groq.replies = [QUOTA]
    services.backup.replies = [answer(None, [DRAFT])]
    case = next(c for c in load_cases(level=1) if c.expect.interrupt_tool == "draft_polite_reminder")
    async with EvalHarness() as harness:
        harness.backup = models.backup_model(MODEL)
        run = await harness.run_case(case, models.groq_model(MODEL))
    result = evaluate(case, run)
    assert result.tools_ok, result.failures()
    assert result.backup_calls == len(services.backup.requests) >= 1
    calls = [s["payload"] for r in run.runs for s in r["steps"] if s["type"] == "model_call"]
    assert calls[0]["model"] == MODEL and "429" in calls[0]["error"]  # both attempts are in the trace
    assert calls[1]["model"] == "@cf/openai/gpt-oss-120b"
