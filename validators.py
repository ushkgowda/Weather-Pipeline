"""Data-quality rules applied to every transformed record before loading."""
from datetime import datetime, timedelta, timezone

REQUIRED = ["city_name", "timestamp", "temperature_c", "humidity", "pressure_hpa", "wind_speed_mps"]

# field -> (min, max) physically plausible bounds
RANGES = {
    "temperature_c": (-90, 60),
    "feels_like_c": (-100, 70),
    "humidity": (0, 100),
    "pressure_hpa": (870, 1085),
    "wind_speed_mps": (0, 120),
    "wind_deg": (0, 360),
    "cloudiness": (0, 100),
    "visibility_m": (0, 100000),
}


def validate_record(rec, now=None):
    """Return a list of problems (empty list = record is clean)."""
    issues = []
    for field in REQUIRED:
        if rec.get(field) in (None, ""):
            issues.append(f"missing {field}")
    for field, (lo, hi) in RANGES.items():
        value = rec.get(field)
        if value is None:
            continue
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            issues.append(f"{field} is not numeric ({value!r})")
        elif not lo <= value <= hi:
            issues.append(f"{field}={value} outside [{lo}, {hi}]")
    ts = rec.get("timestamp")
    if ts:
        try:
            parsed = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            if parsed > (now or datetime.now(timezone.utc)) + timedelta(hours=1):
                issues.append("timestamp is in the future")
        except ValueError:
            issues.append(f"bad timestamp format {ts!r}")
    return issues
