"""Pipeline health checks."""
import logging
from datetime import datetime, timezone

from .config import DB_PATH
from .database import REQUIRED_TABLES, connect

log = logging.getLogger(__name__)
ORDER = {"OK": 0, "WARN": 1, "FAIL": 2}


def _age_minutes(ts):
    dt = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - dt).total_seconds() / 60


def health_check(db_path=DB_PATH, client=None, probe_city=None, max_age_minutes=180):
    """Return a list of {name, status, detail}. Status is OK / WARN / FAIL."""
    checks = []

    def add(name, status, detail):
        checks.append({"name": name, "status": status, "detail": detail})

    try:
        with connect(db_path, read_only=True) as conn:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            add("Database integrity", "OK" if integrity == "ok" else "FAIL", integrity)
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            missing = [t for t in REQUIRED_TABLES if t not in tables]
            add("Schema", "FAIL" if missing else "OK", f"missing: {missing}" if missing else f"{len(REQUIRED_TABLES)} tables present")
            if missing:
                return checks

            row = conn.execute("""SELECT finished_at FROM pipeline_runs
                                  WHERE status IN ('SUCCESS','PARTIAL') ORDER BY run_id DESC LIMIT 1""").fetchone()
            if not row:
                add("Last successful run", "WARN", "no successful runs recorded yet")
            else:
                age = _age_minutes(row["finished_at"])
                status = "OK" if age <= max_age_minutes else "WARN" if age <= 3 * max_age_minutes else "FAIL"
                add("Last successful run", status, f"{age:.0f} min ago (limit {max_age_minutes})")

            runs = conn.execute("SELECT status FROM pipeline_runs ORDER BY run_id DESC LIMIT 10").fetchall()
            if runs:
                ok = sum(1 for r in runs if r["status"] == "SUCCESS")
                rate = 100 * ok / len(runs)
                add("Success rate (last 10 runs)", "OK" if rate >= 80 else "WARN" if rate >= 50 else "FAIL",
                    f"{rate:.0f}% ({ok}/{len(runs)})")

            latest = conn.execute("SELECT MAX(timestamp) FROM weather_data").fetchone()[0]
            if latest:
                age = _age_minutes(latest)
                add("Data freshness", "OK" if age <= max_age_minutes else "WARN", f"newest reading is {age:.0f} min old")
            else:
                add("Data freshness", "WARN", "no weather data loaded")

            rej = conn.execute("""SELECT COALESCE(SUM(records_rejected),0), COALESCE(SUM(records_extracted),0)
                                  FROM (SELECT * FROM pipeline_runs ORDER BY run_id DESC LIMIT 20)""").fetchone()
            if rej[1]:
                pct = 100 * rej[0] / rej[1]
                add("Data quality (rejection rate)", "OK" if pct < 5 else "WARN" if pct < 20 else "FAIL", f"{pct:.1f}% rejected")
    except Exception as err:  # noqa: BLE001
        add("Database", "FAIL", f"cannot open database: {err}")
        return checks

    if client is not None and probe_city:
        try:
            client.fetch_city(probe_city)
            add("API reachable", "OK", f"fetched {probe_city}")
        except Exception as err:  # noqa: BLE001
            add("API reachable", "FAIL", str(err))
    return checks


def overall_status(checks):
    return max((c["status"] for c in checks), key=lambda s: ORDER[s], default="OK")
