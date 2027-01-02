"""LangGraph checkpoint access behind the application-owned session port."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from langchain_core.messages import AIMessage, ToolMessage


# The graph step just before the approval check. A proposal written as this step's
# output goes straight to the approval card, without a model call.
STEP_BEFORE_APPROVAL = "enforce_tool_gate.after_model"
# An unfinished run younger than this may still be working (requests stop at 60 seconds).
RUN_IN_PROGRESS = timedelta(minutes=2)


@dataclass(frozen=True)
class PendingInterrupt:
    """A pending action together with the state visible before any sync."""

    action: dict
    state: dict
    # Actions waiting behind this one. The graph now allows only one at a time;
    # conversations saved before that rule can still hold more.
    hidden_actions: int = 0
    drafted_at: str | None = None  # when the action started waiting for approval


@dataclass(frozen=True)
class SessionRead:
    """The current snapshot plus an interrupt captured before synchronization."""

    snapshot: Any
    pending: PendingInterrupt | None
    sync_error: Exception | None = None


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

    def propose(self, invoice_id: str, values: dict, *, tool: str, args: dict, proposal_id: str,
                note: str, context: Any) -> str:
        """Put *tool* up for the owner's approval, as if the agent had just proposed it.

        Returns "prepared", or why nothing was done: "waiting" (another action is
        up for approval), "busy" (a run is in progress) or "done" (this proposal
        was already made). Raises if the chat doesn't end up waiting for approval.
        """
        snapshot = self.get_state(invoice_id)
        if self.has_interrupt(snapshot):
            return "waiting"
        unfinished = bool(getattr(snapshot, "next", None))
        messages = (getattr(snapshot, "values", None) or {}).get("messages") or []
        if any(message.id == proposal_id for message in messages):
            # Written but never paused means the last attempt was cut short: do it again.
            if not unfinished or messages[-1].id != proposal_id:
                return "done"
        elif unfinished and self._is_running(snapshot):
            return "busy"

        agent, config = self._agent_provider(), self.thread_config(invoice_id)
        call = {"name": tool, "args": args, "id": proposal_id}
        agent.update_state(
            config,
            {**values, "messages": [AIMessage(content=note, tool_calls=[call], id=proposal_id)]},
            as_node=STEP_BEFORE_APPROVAL,
        )
        agent.invoke(None, context=context, config=config)
        pending = self.pending(invoice_id)
        if pending is None or pending.action.get("name") != tool:
            raise RuntimeError(f"{tool} is not waiting for approval")
        return "prepared"

    @staticmethod
    def _is_running(snapshot: Any) -> bool:
        """Whether a run saved this recently. A plain state write also leaves a next step, but isn't a run."""
        created_at = getattr(snapshot, "created_at", None)
        if not created_at or (getattr(snapshot, "metadata", None) or {}).get("source") == "update":
            return False
        return datetime.now(timezone.utc) - datetime.fromisoformat(created_at) < RUN_IN_PROGRESS

    def add_without_running(self, invoice_id: str, messages: list, closing_note: str) -> None:
        """Add *messages* to the conversation without a model call.

        An action still waiting for approval is closed with *closing_note* and never runs.
        """
        history = (getattr(self.get_state(invoice_id), "values", None) or {}).get("messages") or []
        answered = {m.tool_call_id for m in history if isinstance(m, ToolMessage)}
        last = next((m for m in reversed(history) if isinstance(m, AIMessage)), None)
        closed = [ToolMessage(content=closing_note, name=call["name"], tool_call_id=call["id"], status="error")
                  for call in (last.tool_calls if last else []) if call.get("id") not in answered]
        # New input, stopped before the first step. A state write would only empty the approval
        # card: its step would still wait, and a late "approve" could run the action.
        self._agent_provider().invoke(
            {"messages": [*closed, *messages]}, config=self.thread_config(invoice_id), interrupt_before="*")
        # Then end the turn, or a late "approve" would start the agent on these messages.
        self._agent_provider().update_state(self.thread_config(invoice_id), None, as_node="__end__")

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
