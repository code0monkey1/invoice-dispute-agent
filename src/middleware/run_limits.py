"""Stops an agent run that keeps calling the model.

One owner message normally takes two to four model calls. Without a limit, a
model that keeps asking for tools runs until the server's time limit, spending
tokens the whole way.
"""
from langchain.agents.middleware import ModelCallLimitMiddleware, hook_config
from langchain_core.messages import AIMessage

from src.observability.tracer import record_step

MAX_MODEL_CALLS_PER_RUN = 8

LIMIT_MESSAGE = (
    "I stopped because this request was taking too many steps. "
    "Nothing is sent without your approval. Please try asking for one thing at a time."
)


class RunLimitMiddleware(ModelCallLimitMiddleware):
    """The library's per-run counter, with a message for the owner and a trace step."""

    @hook_config(can_jump_to=["end"])
    def before_model(self, state, runtime):
        update = super().before_model(state, runtime)
        if update is None:
            return None
        record_step(runtime, "run_limit", "model_calls", {"limit": self.run_limit})
        return {**update, "messages": [AIMessage(content=LIMIT_MESSAGE)]}


run_limit_middleware = RunLimitMiddleware(run_limit=MAX_MODEL_CALLS_PER_RUN)
