# A client reply withdraws a waiting draft only if it makes the draft outdated

- Status: Accepted
- Date: 2026-12-26

## Context

When a client replied while an email or another action waited for approval, the reply was written to the conversation. Any write there wipes the approval card, so a simple "thanks" cost the owner a draft that was still right. Keeping every draft is wrong too: after "we have paid", a reminder should not wait to be sent.

## Decision

- Before anything is written, a small model compares the reply with the waiting action and answers with one word from a fixed list (`src/domain/reply_review.py`): keep, paid, partly paid, promised, disputed, asked something else, or unsure.
- Only a word that means "outdated" withdraws the action, with a note that says why. Keep, unsure, a slow answer or a failed call all keep it.
- A kept draft shows the client's reply on its card. The agent reads that reply on its next run.
- The model has no tools and never sees the conversation. The note is our own fixed text, so nothing the client writes can appear in it.
- Approving a card that has since been replaced is refused.
- `python -m evals.reply_review` scores the decision on labelled pairs and blocks the merge below 90%, on more than one valid draft dropped, or on any `strict` miss.

## Alternatives

- **Always withdraw.** The old behaviour, which loses valid drafts.
- **Always keep and show both.** The owner could approve a reminder to a client who just paid.
- **Look for keywords.** "I'll pay Friday" and "I paid Friday" need opposite handling, and clients write in many ways.
- **Let the main agent decide.** It has tools and the whole conversation, so instructions hidden in a reply could do more harm.

## Consequences

- A draft is withdrawn only with a reason, and doubt never costs the owner a draft.
- A reply that arrives while something waits needs one more model call, up to 8 seconds on each AI service.
- The model can still be wrong. The eval limits how often, and a wrongly withdrawn draft has to be asked for again.
