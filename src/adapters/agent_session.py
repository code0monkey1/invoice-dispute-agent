"""LangGraph checkpoint access behind the application-owned session port."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import AIMessage, ToolMessage


@dataclass(frozen=True)
class PendingInterrupt:
    """A pending action together with the state visible before any sync."""

    action: dict
    state: dict
    # Actions waiting behind this one. The graph now allows only one at a time;
    # conversations saved before that rule can still hold more.
    hidden_actions: int = 0
    drafted_at: str | None = None  # when the action started waiting for approval

    @property
    def id(self) -> str | None:
        return waiting_call_id(self.state, self.action.get("name"))


@dataclass(frozen=True)
class SessionRead:
    """The current snapshot plus an interrupt captured before synchronization."""

    snapshot: Any
    pending: PendingInterrupt | None
    sync_error: Exception | None = None


def _unanswered_calls(messages: list) -> list[dict]:
    """The tool calls of the last agent turn that have no result yet."""
    answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    last = next((m for m in reversed(messages) if isinstance(m, AIMessage)), None)
    return [call for call in (last.tool_calls if last else []) if call.get("id") not in answered]


def waiting_call_id(state: dict, tool: str | None) -> str | None:
    """Identifies one waiting action, so a decision can't land on a different one."""
    return next((c.get("id") for c in _unanswered_calls(state.get("messages") or []) if c.get("name") == tool), None)


def _same_value(current: Any, persisted: Any) -> bool:
    return current == persisted or (current in (None, "") and persisted in (None, ""))


class LangGraphAgentSession:
    """Owns thread addressing and safe reads around LangGraph state writes.

    The provider is evaluated for every operation so tests can replace the
    dependency container's agent after the adapter has been constructed.
    """

    def __init__(self, agent_provider: Callable[[], Any]):
        self._agent_provider = agent_provider

    @staticmethod
    def thread_config(invoice_id: str) -> dict:
        return {"configurable": {"thread_id": f"invoice-{invoice_id}"}}

    def get_state(self, invoice_id: str) -> Any:
        return self._agent_provider().get_state(self.thread_config(invoice_id))

    def update_state(self, invoice_id: str, values: dict) -> Any:
        return self._agent_provider().update_state(self.thread_config(invoice_id), values)

    def invoke(
        self,
        invoice_id: str,
        payload: Any,
        *,
        context: Any = None,
        config: dict | None = None,
    ) -> dict:
        return self._agent_provider().invoke(
            payload,
            context=context,
            config=config or self.thread_config(invoice_id),
        )

    @staticmethod
    def pending_from_snapshot(snapshot: Any) -> PendingInterrupt | None:
        state = dict(getattr(snapshot, "values", None) or {})
        for task in getattr(snapshot, "tasks", None) or []:
            for interrupt in getattr(task, "interrupts", None) or []:
                value = getattr(interrupt, "value", None)
                if not isinstance(value, dict):
                    continue
                actions = value.get("action_requests") or []
                if actions and isinstance(actions[0], dict):
                    return PendingInterrupt(action=actions[0], state=state, hidden_actions=len(actions) - 1,
                                            drafted_at=getattr(snapshot, "created_at", None))
        return None

    @staticmethod
    def has_interrupt(snapshot: Any) -> bool:
        """Any waiting interrupt, well-formed approval or not."""
        return any(getattr(task, "interrupts", None) for task in (getattr(snapshot, "tasks", None) or []))

    def pending(self, invoice_id: str) -> PendingInterrupt | None:
        return self.pending_from_snapshot(self.get_state(invoice_id))

    def withdraw_pending(self, invoice_id: str, pending: PendingInterrupt, reason: str, messages: list) -> bool:
        """Close the waiting action without running it, and queue *messages* as the agent's next input.

        Returns False, changing nothing, if *pending* is no longer what waits (the
        owner decided meanwhile). After True, invoke with None to run the agent.
        """
        current = self.pending(invoice_id)
        if current is None or pending.id is None or current.id != pending.id:
            return False
        closed = [ToolMessage(content=reason, name=call["name"], tool_call_id=call["id"], status="error")
                  for call in _unanswered_calls(current.state.get("messages") or [])]
        # As new input, stopped before the first step. A state write would only empty the
        # card: its approval step would still wait, and a late "approve" could run the action.
        self._agent_provider().invoke(
            {"messages": [*closed, *messages]}, config=self.thread_config(invoice_id), interrupt_before="*")
        return True

    def read_before_sync(
        self,
        invoice_id: str,
        persisted_state: dict,
        *,
        preserve_pending: bool = False,
    ) -> SessionRead:
        """Capture an interrupt before a state write can clear its details."""
        snapshot = self.get_state(invoice_id)
        pending = self.pending_from_snapshot(snapshot)
        if preserve_pending and self.has_interrupt(snapshot):
            return SessionRead(snapshot=snapshot, pending=pending)

        current = dict(getattr(snapshot, "values", None) or {})
        changes = {
            key: value
            for key, value in persisted_state.items()
            if not _same_value(current.get(key), value)
        }
        if changes:
            try:
                self.update_state(invoice_id, changes)
                snapshot = self.get_state(invoice_id)
            except Exception as exc:
                return SessionRead(snapshot=snapshot, pending=pending, sync_error=exc)
        return SessionRead(snapshot=snapshot, pending=pending)
