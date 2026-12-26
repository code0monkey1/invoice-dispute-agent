"""The daily check for missed payment promises, run by Vercel Schedules.

vercel.json deploys this module as a private service: it has no public URL, so
only Vercel's scheduler can start it. Vercel also imports it at build time,
where the app's settings may be missing, so the app is imported inside the job.
"""
from datetime import timedelta

from vercel.schedules import schedule


# 12:00 UTC is when a calendar day has ended in every time zone, so a promise
# is never called missed while it is still that date where the client is.
@schedule(cron="0 12 * * *", name="prepare-follow-ups", max_duration=timedelta(minutes=5))
def prepare_follow_ups() -> None:
    from src.domain.dates import utc_today
    from web.bootstrap import runtime

    outcomes = runtime.missed_promises.prepare_follow_ups(utc_today())
    print(f"Missed-promise follow-ups: {outcomes or 'none due'}")
    if outcomes.get("failed"):
        # Shows the run as failed in Vercel. The next day's run tries those invoices again.
        raise RuntimeError(f"{outcomes['failed']} follow-up(s) could not be prepared")
