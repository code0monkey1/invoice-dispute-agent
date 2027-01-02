# CI installs from ready-made environments and runs checks side by side

- Status: Accepted
- Date: 2026-12-28

## Context

Measured on GitHub in December 2026, a pull request waited 70 to 100 seconds for Tests and about 110 seconds for Feature evidence. Most of that was setup, not testing:

- `npm ci` took 44 to 53 seconds in every job, with a full download cache. The time goes into unpacking 340 MB, not downloading.
- Feature evidence installed the same packages again, downloaded a browser and upgraded system packages: about 70 seconds before a 13-second test.
- Each check waited for the one before it, on machines with four processors.

The recording that Feature evidence posts to Slack after a merge had also stopped. Since December 2, 2026 GitHub by default refuses to start `pull_request_target` workflows on public repositories, so every run since then ended in `startup_failure`.

## Decision

- `.github/actions/node-env` caches the installed `node_modules`, keyed by `package-lock.json`. `.github/actions/python-env` installs with uv. All jobs that need an environment use these two.
- Backend tests run on every processor (`pytest -n auto`). Lint, frontend tests and the build run at the same time in one job. Any one of them failing fails the job.
- Test-only packages go in `requirements-dev.txt`, so Vercel does not install them.
- Feature evidence runs once when a pull request is opened and edited straight away, not twice.
- After a merge, Feature evidence listens to the push to `main` and looks up the pull request that landed.

## Alternatives

- **Skip the backend tests when only the frontend changed, and the reverse.** Saves little now that both are short, and some tests on each side read the other side's files.
- **Allow `pull_request_target` again in the repository settings.** One click, but it reopens a trigger GitHub blocked because it gives secrets to runs started by a pull request.
- **A Python lock file.** Would make runs repeatable, but changes how package updates reach production. Left as it was.

## Consequences

- The same tests run as before, and the required check names are unchanged.
- The first run after `package-lock.json` changes is as slow as before. Runs on `main` fill the caches that all pull requests read.
- Backend tests must not depend on their order or share files on disk.
- Slack posts after merges start again.
