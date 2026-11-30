"""Central configuration. Values can be overridden with environment variables or a .env file."""
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path=BASE_DIR / ".env"):
    """Tiny .env reader (KEY=VALUE per line) so no extra dependency is needed."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

API_KEY = os.getenv("OPENWEATHER_API_KEY", "").strip()
API_URL = "https://api.openweathermap.org/data/2.5/weather"
DB_PATH = Path(os.getenv("WEATHER_DB", BASE_DIR / "data" / "weather_data.db"))
REPORT_DIR = BASE_DIR / "reports"
LOG_FILE = BASE_DIR / "logs" / "pipeline.log"

DEFAULT_CITIES = [c.strip() for c in os.getenv(
    "WEATHER_CITIES", "Bengaluru,Mumbai,Delhi,Chennai,Kolkata").split(",") if c.strip()]

# Alert thresholds (units: °C, m/s, %, hPa)
THRESHOLDS = {
    "temp_high": 38.0,
    "temp_low": 5.0,
    "wind_high": 10.0,
    "humidity_high": 90.0,
    "pressure_low": 1000.0,
}


def setup_logging(level=logging.INFO, console=True):
    """Configure file (rotating) + console logging once."""
    root = logging.getLogger()
    if getattr(root, "_weather_configured", False):
        return
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")
    file_handler = RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)
    if console:
        stream = logging.StreamHandler()
        stream.setLevel(logging.CRITICAL)  # CLI prints its own summaries; details go to logs/pipeline.log
        stream.setFormatter(fmt)
        root.addHandler(stream)
    root.setLevel(level)
    root._weather_configured = True
