# Payment dates are worked out in code, not by the AI model

- **Status:** Proposed; accepted when PR 55 is merged
- **Date:** 2026-12-28
- **Pull request:** [#55](https://github.com/code0monkey1/invoice-dispute-agent/pull/55)

## Context

A client writes "I'll pay by Friday". The model turned that into a date without being told what day it was or when the client wrote, and the code only checked the format. A Friday in the wrong week, month or year could be saved.

`days_overdue` had a similar problem. It was stored once, when the invoice was added, and went stale in emails and on screen.

## Decision

1. **Code has the last word on a promised date.** The model proposes one. `src/domain/dates.py` counts from the day the client wrote, using the `Date` header in the sender's time zone, or the arrival day if the header is missing or wrong. `src/middleware/promise_dates.py` corrects the proposal before the approval card appears. If no date is believable, the agent asks the owner. The model is never told that today is earlier than the day the client wrote, because a client's calendar can be a day ahead of UTC.
2. **The owner confirms the date.** The card shows the full date with its weekday, and the owner can change it. What they approve is what gets saved.
3. **Store the due date, not the count.** `invoices.due_date` holds `YYYY-MM-DD` text, like `follow_up_date`. `days_overdue()` counts from it on every read.
4. **The confirmation email is optional and off by default.** The date is saved first. The email is then drafted from one standard template and needs its own approval. The agent can't offer this email by itself.
5. **Code fills in names the model leaves as placeholders.** `src/middleware/placeholders.py` replaces text such as `[Client Name]` in chat answers with stored details, as email drafts already did.

## Alternatives

| Option | Why not |
| --- | --- |
| Only tell the model today's date in the prompt | The model can still count wrongly, and a prompt can't guarantee a result. |
| Count from the day the agent runs | A reply handled later would move "Friday" to another week. |
| Update `days_overdue` with a daily job | The number would be wrong whenever the job fails. Counting on read needs no job. |
| Send the confirmation email automatically | Every email to a client needs the owner's approval. |
| Custom tones or saved templates | The owner chose the standard wording for now. |

## Consequences

- Date rules have fast tests that don't need the model, in `tests/test_domain_dates.py` and `tests/test_promise_dates_flow.py`.
- `dates.py` reads English phrases only. If it finds no date in the message, it keeps a proposed date that is within a year of the message, so the owner's check on the card still matters.
- Some phrases have two meanings, such as "next Friday". The code picks one and tells the model to mention the other to the owner.
- Dates typed in the owner's own chat count from the UTC day, which can differ from their local day near midnight.
- Older invoices have no due date. Their count grows from the number entered when they were added, and a stored 0 stays 0.
- The live database needs the `due_date` column before this code is deployed. It was added on 2026-12-28.
