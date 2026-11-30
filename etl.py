"""Extract -> Transform -> Validate -> Load, with run tracking and alert generation."""
import logging
from datetime import datetime, timedelta, timezone

from . import alerts as alert_rules
from .api_client import AuthError, DemoWeatherClient, WeatherAPIError
from .config import DB_PATH, THRESHOLDS
from .database import connect, get_or_create_city, init_db
from .validators import validate_record

log = logging.getLogger(__name__)


class TransformError(ValueError):
    """Raised when an API payload is missing required structure."""


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


# ---------------- Extract ----------------
def extract(client, cities, when=None):
    """Fetch raw payloads. Returns (payloads, errors). Stops early on auth failure."""
    payloads, errors = [], []
    for city in cities:
        try:
            payloads.append(client.fetch_city(city, when=when) if when else client.fetch_city(city))
            log.info("Extracted %s", city)
        except AuthError as err:
            errors.append(f"{city}: {err}")
            log.error("Authentication failed - aborting extraction: %s", err)
            break
        except WeatherAPIError as err:
            errors.append(f"{city}: {err}")
            log.error("Extraction failed for %s: %s", city, err)
    return payloads, errors


# ---------------- Transform ----------------
def transform(raw):
    """Flatten an OpenWeatherMap payload into one clean record."""
    try:
        weather, main = raw["weather"][0], raw["main"]
        rec = {
            "city_name": str(raw["name"]).strip(),
            "country": str(raw.get("sys", {}).get("country", "")).strip(),
            "latitude": raw.get("coord", {}).get("lat"),
            "longitude": raw.get("coord", {}).get("lon"),
            "condition_id": weather.get("id"),
            "condition_main": weather.get("main"),
            "condition_desc": weather.get("description"),
            "timestamp": datetime.fromtimestamp(raw["dt"], tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            "temperature_c": main.get("temp"),
            "feels_like_c": main.get("feels_like"),
            "humidity": main.get("humidity"),
            "pressure_hpa": main.get("pressure"),
            "wind_speed_mps": raw.get("wind", {}).get("speed"),
            "wind_deg": raw.get("wind", {}).get("deg"),
            "cloudiness": raw.get("clouds", {}).get("all"),
            "visibility_m": raw.get("visibility"),
        }
    except (KeyError, IndexError, TypeError, ValueError, OSError) as err:
        raise TransformError(f"malformed payload ({err!r})")
    for key in ("temperature_c", "feels_like_c", "wind_speed_mps"):
        if isinstance(rec[key], (int, float)):
            rec[key] = round(float(rec[key]), 2)
    return rec


# ---------------- Load ----------------
def load(conn, records, thresholds=None):
    """Insert records (idempotent) and create alerts. Returns (loaded, duplicates, alerts_created)."""
    loaded = duplicates = alerts_created = 0
    for rec in records:
        city_id = get_or_create_city(conn, rec["city_name"], rec["country"], rec["latitude"], rec["longitude"])
        if rec["condition_id"] is not None:
            conn.execute("INSERT OR IGNORE INTO weather_conditions (condition_id, main, description) VALUES (?,?,?)",
                         (rec["condition_id"], rec["condition_main"] or "Unknown", rec["condition_desc"]))
        cur = conn.execute(
            """INSERT OR IGNORE INTO weather_data
               (city_id, condition_id, timestamp, temperature_c, feels_like_c, humidity, pressure_hpa,
                wind_speed_mps, wind_deg, cloudiness, visibility_m)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (city_id, rec["condition_id"], rec["timestamp"], rec["temperature_c"], rec["feels_like_c"],
             rec["humidity"], rec["pressure_hpa"], rec["wind_speed_mps"], rec["wind_deg"],
             rec["cloudiness"], rec["visibility_m"]))
        if cur.rowcount == 0:
            duplicates += 1
            continue
        loaded += 1
        for a in alert_rules.evaluate(rec, thresholds or THRESHOLDS):
            conn.execute(
                """INSERT OR IGNORE INTO alerts (city_id, record_id, alert_type, severity, message, value, threshold)
                   VALUES (?,?,?,?,?,?,?)""",
                (city_id, cur.lastrowid, a["alert_type"], a["severity"], a["message"], a["value"], a["threshold"]))
            alerts_created += 1
    return loaded, duplicates, alerts_created


# ---------------- Orchestration ----------------
def process_payloads(payloads):
    """Transform + validate. Returns (clean_records, rejected_count, rejection_messages)."""
    clean, rejected, messages = [], 0, []
    for raw in payloads:
        try:
            rec = transform(raw)
        except TransformError as err:
            rejected += 1
            messages.append(str(err))
            log.warning("Rejected payload: %s", err)
            continue
        issues = validate_record(rec)
        if issues:
            rejected += 1
            messages.append(f"{rec['city_name']}: {'; '.join(issues)}")
            log.warning("Rejected %s: %s", rec["city_name"], "; ".join(issues))
        else:
            clean.append(rec)
    return clean, rejected, messages


def run_pipeline(cities, client, db_path=DB_PATH, source="api"):
    """Run one full ETL cycle and record it in pipeline_runs. Never raises for expected failures."""
    init_db(db_path)
    with connect(db_path) as conn:
        run_id = conn.execute("INSERT INTO pipeline_runs (started_at, source, cities_requested) VALUES (?,?,?)",
                              (_now(), source, len(cities))).lastrowid
    log.info("Run %d started (%d cities, source=%s)", run_id, len(cities), source)
    summary = {"run_id": run_id, "extracted": 0, "loaded": 0, "rejected": 0, "duplicates": 0,
               "alerts": 0, "errors": [], "status": "FAILED"}
    try:
        payloads, errors = extract(client, cities)
        clean, rejected, reject_msgs = process_payloads(payloads)
        with connect(db_path) as conn:
            loaded, dupes, new_alerts = load(conn, clean)
        summary.update(extracted=len(payloads), loaded=loaded, rejected=rejected, duplicates=dupes,
                       alerts=new_alerts, errors=errors + reject_msgs)
        if not errors and not rejected:
            summary["status"] = "SUCCESS"
        elif len(payloads) > 0 and (loaded > 0 or dupes > 0):
            summary["status"] = "PARTIAL"
    except Exception as err:  # noqa: BLE001 - last line of defence so the scheduler keeps running
        log.exception("Run %d crashed", run_id)
        summary["errors"].append(f"unexpected error: {err}")
    with connect(db_path) as conn:
        conn.execute(
            """UPDATE pipeline_runs SET finished_at=?, status=?, records_extracted=?, records_loaded=?,
               records_rejected=?, duplicates=?, error_message=? WHERE run_id=?""",
            (_now(), summary["status"], summary["extracted"], summary["loaded"], summary["rejected"],
             summary["duplicates"], "; ".join(summary["errors"])[:1000] or None, run_id))
    log.info("Run %d finished: %s (loaded=%d rejected=%d dupes=%d alerts=%d)", run_id, summary["status"],
             summary["loaded"], summary["rejected"], summary["duplicates"], summary["alerts"])
    return summary


def backfill_demo(cities, days=7, step_hours=3, db_path=DB_PATH):
    """Generate simulated history so analytics/reports have data to work with (demo mode only)."""
    init_db(db_path)
    client = DemoWeatherClient()
    end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    steps = int(days * 24 / step_hours)
    payloads = []
    for i in range(steps, 0, -1):
        when = end - timedelta(hours=i * step_hours)
        for city in cities:
            try:
                payloads.append(client.fetch_city(city, when=when))
            except WeatherAPIError as err:
                log.error("Backfill skipped %s: %s", city, err)
    clean, rejected, _ = process_payloads(payloads)
    with connect(db_path) as conn:
        loaded, dupes, new_alerts = load(conn, clean)
        conn.execute(
            """INSERT INTO pipeline_runs (started_at, finished_at, status, source, cities_requested,
               records_extracted, records_loaded, records_rejected, duplicates)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (_now(), _now(), "SUCCESS", "demo-backfill", len(cities), len(payloads), loaded, rejected, dupes))
    return {"loaded": loaded, "duplicates": dupes, "rejected": rejected, "alerts": new_alerts}
