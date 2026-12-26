# TODOs

Deferred from the agent observability and evals work (Nov 2026). Each item says why it matters and where to start.

## P1

### Decide whether `update_invoice_details` needs an approval card
- **Why:** the agent can call it without approval in an owner's chat. The next database sync reverts its changes, and the recipient always comes from the invoice row, so the risk is low. Client replies can't use it (`OWNER_ONLY_TOOLS`).

### Fix the empty reply on small-claims questions
- **Why:** in every live run, `l3-small-claims-help` ("How do I file in small claims court for this invoice?") gets a model call with **no content and no tool call**. The trace shows an empty response, so the user sees nothing. It's the one golden case failing in `evals/results/baseline.json`.
- **Start:** reproduce the single case with the harness, and compare `openai/gpt-oss-120b` reasoning settings (for example `reasoning_effort` or a larger `max_tokens`) or another model via `GROQ_MODEL`. Accept the fix with `python -m evals.run --write-baseline`.

## P2

- **Partial trace flush on timeouts:** a run killed by Vercel's 60 s limit never writes its trace (the recorder flushes in `finally`). Flush incrementally, or write the run row first and the steps as they come.
- **Cursor ties:** `/traces` pages on `started_at` only, so two runs started in the same millisecond at a page boundary could skip one. Use `(started_at, id)` as the cursor.
- **Frontend lint:** `npm run lint` has 4 errors that predate this work (`DraftApproval.tsx`, `GoogleCallback.tsx`, `AuthContext.tsx`). Fix them, then add lint to `.github/workflows/tests.yml`.
- **Upstream serializer warning:** every agent call logs a Pydantic "Expected `none`… field_name='context'" warning, from LangGraph serializing the `FreelancerContext` dataclass. That is thousands of lines per eval-heavy test run. Check whether a newer `langgraph` fixes it before filtering it.
- **Duplicate `/api/health` route:** `api/index.py` defines it twice, and the first (diagnostic) one wins. Remove the second.

## P3

- **OpenTelemetry export** if traces need to reach a backend other than LangSmith (done: LangSmith, via `LANGSMITH_*` env vars).
- **Score production runs online:** sample real (redacted) runs nightly through the tone judge and alert on drift.
- **Real `edit` decisions:** the app sends an edited draft as an approval plus text, so the agent never learns a human changed its draft (traces label it `approved_with_edits`). Sending `{"type": "edit"}` would let the model learn from the edits.
