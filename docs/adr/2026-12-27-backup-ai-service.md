# Cloudflare Workers AI answers when Groq can't

- Status: Accepted
- Date: 2026-12-27

## Context

Groq's free plan allows 100 requests a day for each model. One full run of the agent eval uses about 80, so one agent change a day could pass the required check. The live app has the same limit, and stops answering when Groq is out of quota or down.

## Decision

- When Groq is out of quota, unreachable, too slow or refuses the account, the same model on Cloudflare Workers AI answers instead (`src/models.py`, `src/adapters/cloudflare_ai.py`).
- A bad request or a bad answer does not switch, so real faults still show.
- The agent, invoice reader, summaries, outdated-draft check, evals and tone judge all use it. Tools, prompts and approvals are the same on both services.
- It is off unless `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_AI_TOKEN` are both set.
- The eval scorecard says how many agent calls the backup answered, and `python -m evals.run --backup-only` tests the agent on it alone.

## Alternatives

Limits checked on 2026-12-27.

- **A second Groq account.** Groq's policy bans using several accounts to get past its limits.
- **Groq's paid plan.** The simplest fix, but the owner chose to stay on free plans for now.
- **Cerebras.** Has the same model, but needs a payment card and its credit expires after 30 days.
- **OpenRouter's free models.** 50 requests a day, and this model is no longer among them.
- **Google Gemini's free tier.** A different model, so prompts and evals would need tuning twice.

## Consequences

- Cloudflare's free allowance covers about two full evals a day. Past it, calls fail instead of costing money.
- Client details reach a second company when the backup answers. Cloudflare says it doesn't train on them.
- With a backup, the app switches at once instead of retrying Groq.
- The server package grows by about 17 MB (`langchain-openai`).
- The summary eval's judge has no backup, because that model would use most of the free allowance.
- Workers AI stops a reply after 256 tokens unless told otherwise, so every call sends a limit (4,096 by default).
- One full agent eval on Cloudflare uses about 4,000 of the 10,000 free neurons a day.
