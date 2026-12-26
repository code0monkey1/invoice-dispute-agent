"""Settles the date of a promise to pay before the owner sees its approval card.

The model only proposes a date. src/domain/dates.py works out which day the
client named, counted from the day they wrote it, and that day is what the
card shows and what approving saves.
"""
from langchain.agents.middleware import after_model
from langchain_core.messages import AIMessage

from src.domain.dates import settle_promise_date
from src.observability.tracer import record_step

ASK_FOR_DATE = (
    "The client seems to agree to pay, but I can't tell by which date, so I haven't proposed saving one. "
    "Which date should I record?"
)


@after_model
def settle_promise_dates(state, runtime) -> dict | None:
    messages = state.get("messages") or []
    wrote = getattr(runtime.context, "message_date", None)
    # A run resumed after a decision has no message_date: the owner has already
    # seen the date, and what they said about it wins.
    if wrote is None or not messages or not isinstance(messages[-1], AIMessage):
        return None
    last = messages[-1]
    calls, changed = [], False
    for call in last.tool_calls:
        if call["name"] == "mark_invoice_pending":
            proposed = (call.get("args") or {}).get("follow_up_date")
            settled = settle_promise_date(proposed, runtime.context.message_text, wrote)
            if settled != proposed:
                changed = True
                record_step(runtime, "date_settled", call["name"], {"proposed": proposed, "settled": settled})
                if settled is None:
                    continue
                call = {**call, "args": {**call["args"], "follow_up_date": settled}}
        calls.append(call)
    if not changed:
        return None
    # Same id, so this replaces the model's message instead of adding one.
    content = last.content if calls else ASK_FOR_DATE
    return {"messages": [AIMessage(content=content, tool_calls=calls, id=last.id)]}
