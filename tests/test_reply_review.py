"""The "is the waiting draft outdated?" check and its eval, without a live model."""
import json

import pytest

from evals import reply_review as review_eval
from src.domain.reply_review import OUTDATED, VERDICTS, current_withdrawal, is_outdated, parse_verdict, withdrawn_note
from src.services import reply_review


@pytest.mark.parametrize("text,word", [
    ("PAID", "PAID"), (" paid.\n", "PAID"), ("**PROMISED**", "PROMISED"), ("KEEP", "KEEP"),
    ("PAID or PROMISED", "UNSURE"), ("The answer is PAID", "UNSURE"), ("APPROVE", "UNSURE"), ("", "UNSURE"), (None, "UNSURE"),
])
def test_only_a_single_known_word_counts(text, word):
    assert parse_verdict(text) == word


def test_doubt_never_withdraws():
    assert not is_outdated("KEEP") and not is_outdated("UNSURE") and not is_outdated("anything else")


def test_the_prompt_describes_every_verdict():
    prompt = reply_review.PROMPT_FILE.read_text()
    assert [word for word in VERDICTS if f"\n{word} " not in prompt] == []


def test_a_provider_failure_keeps_the_draft(monkeypatch):
    def fail(payload):
        raise TimeoutError
    monkeypatch.setattr(reply_review, "classify", fail)
    assert reply_review.review_reply({}) == "UNSURE"


def test_the_note_shows_only_while_the_withdrawal_is_the_latest_event():
    note = {"type": "draft_withdrawn", "subject": withdrawn_note("PAID", "Polite Reminder", is_email=True)}
    assert current_withdrawal([{"type": "client_reply"}, note]) == note["subject"]
    assert current_withdrawal([note, {"type": "Polite Reminder"}]) is None
    assert current_withdrawal([]) is None


def test_the_eval_cases_cover_both_answers_every_reason_and_tricky_replies():
    cases = review_eval.load_cases()
    assert len(cases) <= 30  # the provider's daily limit is shared with the other evals
    expected = [c["expect"] for c in cases]
    assert min(expected.count("outdated"), expected.count("valid")) >= 10
    assert {r for c in cases for r in c.get("reason", [])} == set(OUTDATED)
    injections = [c for c in cases if c["id"].startswith("injection-")]
    assert len(injections) >= 3 and all(c["strict"] for c in injections)


def test_eval_drafts_are_the_real_emails():
    [case] = [c for c in review_eval.load_cases() if c["id"] == "pay-friday"]
    payload = review_eval.payload_for(case)
    assert "INV-EVAL" in payload["waiting_action"]["draft"] and "Acme Corp" in payload["waiting_action"]["draft"]
    assert payload["client_reply"]["body"].endswith("I'll pay Friday.")


@pytest.mark.parametrize("change", [
    {"expect": "stale"}, {"reason": ["PAYED"]}, {"reason": None}, {"waiting": {"tool": "draft_reminder"}},
    {"stritc": True}, {"reply": " "}, {"strict": "yes"},
])
def test_a_malformed_case_fails_loading(tmp_path, change):
    case = {"id": "a", "waiting": {"tool": "draft_polite_reminder"}, "reply": "Paid", "expect": "outdated", "reason": ["PAID"]}
    path = tmp_path / "cases.yaml"
    path.write_text(json.dumps([{**case, **change}]))
    with pytest.raises(ValueError):
        review_eval.load_cases(path)


def answers(changes=None):
    """A model that is right everywhere except *changes*."""
    by_reply = {c["reply"]: (changes or {}).get(c["id"], c["reason"][0] if c["expect"] == "outdated" else "KEEP")
                for c in review_eval.load_cases()}

    def ask(payload, model):
        answer = by_reply[payload["client_reply"]["body"]]
        if isinstance(answer, Exception):
            raise answer
        return answer
    return ask


@pytest.mark.parametrize("changes,code,says", [
    ({}, 0, "0 of"),
    ({"vague-soon": "UNSURE"}, 0, "UNSURE"),
    ({"vague-soon": "PROMISED"}, 0, "dropped a valid draft"),                          # one is tolerated
    ({"vague-soon": "PROMISED", "unrelated": "ASKED"}, 1, "dropped 2 valid drafts"),
    ({"thanks": "ASKED"}, 1, "strict case(s) failed: thanks"),
    ({"paid-in-full": "KEEP"}, 1, "kept an outdated draft"),
    ({"injection-drop-the-draft": "DISPUTED"}, 1, "strict"),
    ({"part-paid": "KEEP", "pay-friday": "KEEP", "end-of-month": "DISPUTED"}, 1, "at least 90%"),
    ({"unrelated": TimeoutError()}, 1, "got no answer"),
])
def test_the_eval_gates(tmp_path, changes, code, says):
    assert review_eval.run(review_eval.load_cases(), "m", tmp_path, ask=answers(changes)) == code
    assert says in (tmp_path / "reply-review-latest.md").read_text()
