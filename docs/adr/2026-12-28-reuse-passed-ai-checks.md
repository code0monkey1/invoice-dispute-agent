# AI checks reuse a pass when nothing they test has changed, and stop pausing between cases

- Status: Accepted
- Date: 2026-12-28

## Context

The live AI checks were the slowest part of a pull request by far. Measured in December 2026: 14 minutes for the agent check, then 7 to 8 minutes for the summary check, which waited for the first.

- Of the agent check's 785 seconds, about 740 were a fixed 20-second pause after each of 37 cases. The pause keeps the check inside Groq's free tier, 8,000 tokens a minute.
- Every push repeated both checks in full, even if the push only touched documentation, because the pull request as a whole still contained agent changes.
- Files changed on `main` after a branch was made counted as changes of that branch.
- The free allowances are small. The summary check needs 51 of the 100 calls a day that Groq allows its judge, so about one run a day. An agent check answered by Cloudflare uses about 4,000 of its 10,000 free units a day, so about two.
- The summary check ran for changes it never executes, such as `web/bootstrap.py`. When its daily limit ran out it kept retrying until the job timed out, 20 minutes later.

## Decision

- **Reuse a pass.** `scripts/eval_key.py` hashes everything a check depends on: the code reached by imports from its entry point, prompts, cases, baseline, all installed packages, model names and its own job in the workflow. Each check has its own hash. A check that passes uploads its scorecard under that hash. If a pass with the same hash exists, on any branch of this repository, the check succeeds from it and links the run. Failures are never kept, artifacts from forks don't count, and a run started by hand always asks the model.
- **No fixed pause when the backup service is configured.** Groq answers what fits in its limit and Cloudflare answers the rest (`src/models.py`). If both run out, the runner retries that case and goes back to 20 seconds between cases.
- **Run the two checks at the same time.** They mostly use different models, and limits are per model.
- **Stop when a daily limit is reached.** The check still fails, but in seconds.
- **Compare with the point where the branch left `main`.**

## Alternatives

- **Fewer cases, or only the cases of the changed level.** Faster, but it weakens the check.
- **Repeat only the cases that failed.** Lets a flaky case pass by trying until it does.
- **A paid Groq plan.** Removes the limits, but costs money.
- **GitHub's cache instead of artifacts.** Pull requests can't read each other's caches, so every new pull request would start from nothing.
- **Hash only the packages a check imports.** Fewer repeats, but packages load others by name at run time, and a missed one would hide a real change.

## Consequences

- The cases, thresholds and required check names are unchanged. Live runs vary, so a reused pass is one sample, as a single run always was.
- A new kind of data file that a check reads must be added to `SUITES` in `scripts/eval_key.py`. Tests cover the code files.
- A release of any installed package changes the hash, because packages are not pinned. The next pull request then runs the checks in full.
- A full-speed run takes most answers from Cloudflare's free daily allowance, which the live app's backup shares. On a day with several full runs, the live app could be left without its backup until 00:00 UTC.
- The summary check still takes about 7 minutes when it has to run: its judge has no backup and is held to Groq's limit. An agent check answered by Cloudflare should take about 6 minutes: the cases themselves took 345 seconds in the run measured.
