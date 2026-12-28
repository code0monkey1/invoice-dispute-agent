# Prepare missed-promise follow-ups with a daily job, for approval

- Status: proposed (accepted when its pull request merges)
- Date: 2026-12-26

## Context

A client can promise to pay by a date, saved as `invoices.follow_up_date`. Nothing happened when that date passed: the dashboard said "Promise missed", but not in red, and the app only acts when someone opens it or a client replies.

The owner asked for the missed date in red and, one day after it, an email that says how many days have passed. The email must wait for the owner's approval.

So something has to wake the app up once a day. A repeated run must not create a second draft, and a draft must not replace something the owner is already deciding on.

## Decisions

1. **A private daily job starts it.** Vercel Schedules runs `jobs/missed_promises.py` at 12:00 UTC, when the promised date has ended in every time zone. The job has no public URL, so there is no secret to manage. It works on the current free plan.
2. **The email is a fixed template, not written by the model.** The tool `draft_missed_promise_followup` is never offered to the model. The job makes no AI call, so it costs nothing, can't be rate limited and always says the same thing.
3. **It uses the existing approval step.** `agent_session.propose` writes the proposal into the invoice's saved chat just before the approval step, then lets the graph pause there. The card, approve, reject, sending and logging are the same as for any other draft.
4. **One draft per promised date.** The proposal's id contains the date. A repeated run finds that id and stops, and a new promised date gets a new draft. No new table is needed.
5. **Something already waiting is left alone.** The job skips that invoice and tries again the next day, until 30 days after the promised date.
6. **The day count is corrected on approval.** The owner may approve days later, so the number in the approved text is updated then. Days are counted in UTC.

## Alternatives considered

- **A public route called by a cron job.** It needs a shared secret and leaves a public address that starts work.
- **Checking when the owner opens the dashboard.** No job is needed, but nothing would be ready until they visit.
- **Letting the model write the email.** The wording would vary, and each email would use the limited daily AI requests.
- **A separate table of pending follow-ups.** The approval state would live in two places and could disagree.
- **Sending without approval.** Against the rule that a person approves every email.

## Consequences

- When this first goes live, promises missed in the last 30 days get a draft on the first run. Older ones get none.
- Vercel Schedules is in beta. On the free plan a run can start up to 15 minutes late, and a failed run is not retried until the next day. A run with any failure is marked as failed in Vercel.
- The date turns red the day after the promised date in the owner's browser, while the job uses UTC. The two can differ by some hours.
- `propose` depends on the name of a step inside the LangGraph agent. The tests run the real graph and fail if an upgrade changes that name.
- New schedules start active in production and inactive in previews, so the first real run happens after merging.
