# An agent run stops after 8 model calls

- Status: Accepted
- Date: 2026-12-26

## Context

A model that keeps asking for tools ran until something else stopped it. In a test, one message made 150 model calls. That spends the AI quota and can use up the server's 60-second limit. A normal message takes two to four calls.

## Decision

- `src/middleware/run_limits.py` ends a run after 8 model calls, tells the owner, and records a trace step.
- Each attempt at a model call times out after 20 seconds (`src/agent.py`).

## Alternatives

- **LangGraph's recursion limit.** It counts graph steps, not model calls, and ends in an error instead of a message.
- **A limit on tokens or cost.** Closer to what we pay, but harder to explain and to test.

## Consequences

- A stuck run costs at most 8 calls, and the owner is told why it stopped.
- A request that really needs more than 8 calls is cut short, and the owner has to split it.
- The timeout applies to each attempt and the Groq client retries, so it is not a deadline for the whole request.
