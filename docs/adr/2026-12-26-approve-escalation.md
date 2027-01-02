# The agent asks before it escalates, one approval at a time

- Status: Accepted
- Date: 2026-12-26

## Context

Each escalation level unlocks stronger tools, up to a final legal notice. Emails needed approval, but `escalate_dispute` didn't. In one message the agent could take an invoice from Friendly to Legal, and text in an earlier client reply could prompt it to.

The agent could also ask for two approvals at once. Only the first was shown, the second was lost, and the next decision failed.

## Decision

- `escalate_dispute` waits for the owner's approval, like emails and payments. `src/middleware/approval_policy.py` is the one list of tools that need it. The owner's own Escalate button is unchanged.
- One action waits at a time. The agent proposes the next one after the decision.
- The app never approves an action by itself. An action it has no special card for gets a generic one.
- Prompt-injection eval cases are `strict`: one failure blocks the merge.

## Alternatives

- **Rely on the levels alone.** They limit which tools are offered, but the agent could change the level itself.
- **Rely on the prompt.** A client's email can contain instructions too, so the limit has to be in code.
- **Show several approvals together.** Each decision can change what should come next, and approving a list invites skimming.

## Consequences

- Nothing the agent does alone can unlock the legal tools.
- Escalating through chat takes one more click for each level.
- A browser tab still open on the version before this change approves an escalation card by itself until it is reloaded.
