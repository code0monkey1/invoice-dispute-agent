# Chats pause when Postgres is down, and never move to memory

- Status: Accepted
- Date: 2026-12-26

## Context

Conversations, including actions waiting for approval, live only in the LangGraph checkpoint in Postgres. When a server started while Postgres was unreachable, it kept them in its own memory until it restarted, then lost them. Other servers never saw them. An approval could vanish, or look as if nothing was waiting.

## Decision

- In production, conversations are never kept in memory. When the store can't be used, calls raise `ConversationStoreUnavailable` (`src/ports.py`) and nothing is sent. The app reconnects by itself.
- That error is never treated as an empty chat or as "no approval waiting".
- The rest of the invoice page keeps working from its own tables: details, saved summary, email log and settling. The chat area shows a notice and keeps typed text.
- `/api/health` reports `degraded` with the reason.
- `langgraph-checkpoint-postgres` is pinned to a minor version, because a release with new migrations makes chats unavailable until `python -m src.checkpoint_setup` runs.

Memory is still used for local runs and tests, when `DATABASE_URL` is not set.

## Alternatives

- **Keep the memory fallback.** The chat seems to work, then loses approvals without a word.
- **Chat without history during an outage.** The agent would answer without knowing what was already sent or is waiting.
- **Copy conversations to a second store.** Two copies can disagree about an approval, and it is a lot to run for rare outages.

## Consequences

- An outage is visible, and no approval is lost because of it.
- Chatting and approving stop until Postgres is back.
- Known limits: if an email was sent but its log entry also failed, approving the card again could send a duplicate. A client reply that arrives during an outage is saved, but not analyzed later by itself.
