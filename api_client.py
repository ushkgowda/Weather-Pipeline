"""OpenWeatherMap client (retries, timeouts, error handling) plus an offline demo client."""
import logging
import math
import random
import time
from datetime import datetime, timezone

import requests

from .config import API_URL

log = logging.getLogger(__name__)


class WeatherAPIError(Exception):
    """Base error for API problems."""


class AuthError(WeatherAPIError):
    """Invalid / inactive API key (HTTP 401). Retrying will not help."""


class CityNotFoundError(WeatherAPIError):
    """City not recognised by the API (HTTP 404)."""


class WeatherAPIClient:
    """Fetches current weather for a city from OpenWeatherMap."""

    def __init__(self, api_key, session=None, timeout=10, retries=3, backoff=1.5, sleep=time.sleep):
        if not api_key:
            raise AuthError("No API key configured. Set OPENWEATHER_API_KEY.")
        self.api_key = api_key
        self.session = session or requests.Session()
        self.timeout, self.retries, self.backoff, self._sleep = timeout, retries, backoff, sleep

    def fetch_city(self, city):
        params = {"q": city, "appid": self.api_key, "units": "metric"}
        last_error = None
        for attempt in range(1, self.retries + 1):
            try:
                resp = self.session.get(API_URL, params=params, timeout=self.timeout)
            except (requests.Timeout, requests.ConnectionError) as err:
                last_error = f"network error: {err}"
            else:
                if resp.status_code == 200:
                    try:
                        return resp.json()
                    except ValueError:
                        raise WeatherAPIError("API returned invalid JSON")
                if resp.status_code == 401:
                    raise AuthError("API key rejected (401). New keys can take ~2 hours to activate.")
                if resp.status_code == 404:
                    raise CityNotFoundError(f"City not found: {city}")
                if resp.status_code == 429 or resp.status_code >= 500:
                    last_error = f"HTTP {resp.status_code} (will retry)"
                else:
                    raise WeatherAPIError(f"Unexpected HTTP {resp.status_code}")
            if attempt < self.retries:
                delay = self.backoff ** attempt
                log.warning("%s: %s - retry %d/%d in %.1fs", city, last_error, attempt, self.retries - 1, delay)
                self._sleep(delay)
        raise WeatherAPIError(f"{city}: gave up after {self.retries} attempts ({last_error})")


# name -> (display name, country, lat, lon, mean temp C, daily swing C, base humidity %)
_PROFILES = {
    "bengaluru": ("Bengaluru", "IN", 12.9716, 77.5946, 24.0, 4.0, 65),
    "mumbai": ("Mumbai", "IN", 19.0760, 72.8777, 29.0, 3.0, 75),
    "delhi": ("Delhi", "IN", 28.6139, 77.2090, 27.0, 9.0, 55),
    "chennai": ("Chennai", "IN", 13.0827, 80.2707, 30.0, 3.5, 70),
    "kolkata": ("Kolkata", "IN", 22.5726, 88.3639, 28.0, 5.0, 72),
    "hyderabad": ("Hyderabad", "IN", 17.3850, 78.4867, 27.0, 6.0, 55),
    "london": ("London", "GB", 51.5072, -0.1276, 12.0, 5.0, 75),
    "new york": ("New York", "US", 40.7128, -74.0060, 14.0, 8.0, 60),
}
_CONDITIONS = [(800, "Clear", "clear sky"), (801, "Clouds", "few clouds"), (803, "Clouds", "broken clouds"),
               (500, "Rain", "light rain"), (501, "Rain", "moderate rain"), (701, "Mist", "mist")]


class DemoWeatherClient:
    """Simulates OpenWeatherMap responses (same JSON shape) so the project runs offline."""

    def fetch_city(self, city, when=None):
        profile = _PROFILES.get(city.strip().lower())
        if not profile:
            raise CityNotFoundError(f"City not found (demo mode knows: {', '.join(p[0] for p in _PROFILES.values())})")
        name, country, lat, lon, base, swing, base_hum = profile
        when = when or datetime.now(timezone.utc)
        rng = random.Random(f"{name}-{when:%Y%m%d%H}")
        local_hour = (when.hour + when.minute / 60 + lon / 15) % 24
        diurnal = math.sin(2 * math.pi * (local_hour - 9) / 24)      # warmest mid-afternoon
        temp = base + swing / 2 * diurnal + rng.gauss(0, 0.8)
        if rng.random() < 0.04:
            temp += rng.uniform(6, 11)                                 # occasional heat spike
        humidity = int(max(15, min(100, base_hum - 12 * diurnal + rng.gauss(0, 5))))
        weights = [3, 3, 3, 1 + humidity / 40, humidity / 60, humidity / 80]
        cid, main, desc = rng.choices(_CONDITIONS, weights=weights)[0]
        return {
            "coord": {"lon": lon, "lat": lat},
            "weather": [{"id": cid, "main": main, "description": desc, "icon": "01d"}],
            "main": {"temp": round(temp, 2), "feels_like": round(temp + (humidity - 50) / 25, 2),
                     "pressure": int(1010 + rng.gauss(0, 4)), "humidity": humidity},
            "visibility": int(max(800, 10000 - (humidity - 50) * 80 + rng.gauss(0, 400))),
            "wind": {"speed": round(abs(rng.gauss(3.2, 1.8)), 2), "deg": rng.randint(0, 359)},
            "clouds": {"all": min(100, max(0, int(rng.gauss(40 + (humidity - 60), 25))))},
            "dt": int(when.timestamp()),
            "sys": {"country": country},
            "name": name,
            "cod": 200,
        }
