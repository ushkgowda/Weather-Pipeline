"""Simple interval scheduler for automated collection."""
import logging
import time

log = logging.getLogger(__name__)


def run_every(minutes, job, max_runs=None, sleep=time.sleep):
    """Call job() every `minutes`. A failing job is logged and the loop carries on. Ctrl+C stops it."""
    runs = 0
    try:
        while max_runs is None or runs < max_runs:
            try:
                job()
            except Exception:  # noqa: BLE001
                log.exception("Scheduled job failed; will retry next interval")
            runs += 1
            if max_runs is not None and runs >= max_runs:
                break
            sleep(minutes * 60)
    except KeyboardInterrupt:
        log.info("Scheduler stopped by user after %d runs", runs)
    return runs
