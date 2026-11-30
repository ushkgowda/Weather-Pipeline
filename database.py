"""SQLite schema (5 normalized tables) and connection helpers."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS cities (
    city_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    city_name   TEXT NOT NULL,
    country     TEXT NOT NULL DEFAULT '',
    latitude    REAL,
    longitude   REAL,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (city_name, country)
);

CREATE TABLE IF NOT EXISTS weather_conditions (
    condition_id INTEGER PRIMARY KEY,          -- OpenWeatherMap condition code (e.g. 800)
    main         TEXT NOT NULL,                -- Clear, Clouds, Rain ...
    description  TEXT
);

CREATE TABLE IF NOT EXISTS weather_data (
    record_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    city_id        INTEGER NOT NULL,
    condition_id   INTEGER,
    timestamp      TIMESTAMP NOT NULL,         -- observation time, UTC
    temperature_c  REAL,
    feels_like_c   REAL,
    humidity       INTEGER,
    pressure_hpa   REAL,
    wind_speed_mps REAL,
    wind_deg       INTEGER,
    cloudiness     INTEGER,
    visibility_m   INTEGER,
    ingested_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (city_id, timestamp),
    FOREIGN KEY (city_id) REFERENCES cities (city_id),
    FOREIGN KEY (condition_id) REFERENCES weather_conditions (condition_id)
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id             INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at         TIMESTAMP NOT NULL,
    finished_at        TIMESTAMP,
    status             TEXT NOT NULL DEFAULT 'RUNNING',   -- RUNNING / SUCCESS / PARTIAL / FAILED
    source             TEXT,
    cities_requested   INTEGER DEFAULT 0,
    records_extracted  INTEGER DEFAULT 0,
    records_loaded     INTEGER DEFAULT 0,
    records_rejected   INTEGER DEFAULT 0,
    duplicates         INTEGER DEFAULT 0,
    error_message      TEXT
);

CREATE TABLE IF NOT EXISTS alerts (
    alert_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    city_id     INTEGER NOT NULL,
    record_id   INTEGER NOT NULL,
    alert_type  TEXT NOT NULL,
    severity    TEXT NOT NULL,
    message     TEXT NOT NULL,
    value       REAL,
    threshold   REAL,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (record_id, alert_type),
    FOREIGN KEY (city_id) REFERENCES cities (city_id),
    FOREIGN KEY (record_id) REFERENCES weather_data (record_id)
);

CREATE INDEX IF NOT EXISTS idx_weather_city_time ON weather_data (city_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_weather_time ON weather_data (timestamp);
CREATE INDEX IF NOT EXISTS idx_alerts_created ON alerts (created_at);
"""

REQUIRED_TABLES = ["cities", "weather_conditions", "weather_data", "pipeline_runs", "alerts"]


@contextmanager
def connect(db_path=DB_PATH, read_only=False):
    """Yield a connection; commit on success, roll back on error, always close."""
    db_path = Path(db_path)
    if read_only:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    else:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        if not read_only:
            conn.commit()
    except Exception:
        if not read_only:
            conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path=DB_PATH):
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)


def get_or_create_city(conn, name, country, lat=None, lon=None):
    row = conn.execute("SELECT city_id FROM cities WHERE city_name = ? AND country = ?",
                       (name, country)).fetchone()
    if row:
        return row["city_id"]
    cur = conn.execute("INSERT INTO cities (city_name, country, latitude, longitude) VALUES (?,?,?,?)",
                       (name, country, lat, lon))
    return cur.lastrowid
