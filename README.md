# 🌦️ Weather Data Pipeline System

End-to-end data-engineering project: **OpenWeatherMap API → ETL → SQLite → analytics, reports, alerts and monitoring.**

## Features
| Requirement | Where |
|---|---|
| SQLite with 3+ normalized tables (5 here) | `src/database.py` |
| OpenWeatherMap API client | `src/api_client.py` |
| ETL with error handling + logging | `src/etl.py`, `src/config.py` |
| Data validation / quality checks | `src/validators.py` |
| Automated scheduling | `src/scheduler.py` (`python main.py schedule`) |
| Historical analysis query system | `src/analytics.py` (`python main.py query ...`) |
| Automated reports + alerts | `src/reports.py`, `src/alerts.py` |
| Pipeline monitoring / health checks | `src/monitor.py` (`python main.py health`) |
| Unit tests (25) | `tests/` |

## Setup
```bash
pip install -r requirements.txt
cp .env.example .env          # then put your OpenWeatherMap key in .env
python main.py init
```
Get a free key at https://openweathermap.org/api (new keys can take up to ~2 hours to activate).

**No key yet?** Add `--demo` to any collecting command. Demo mode generates simulated data in the *same JSON format* as the real API, so everything else works identically.

## Usage
```bash
python main.py run                      # one ETL cycle with real API (demo mode if no key)
python main.py run --demo               # force simulated data
python main.py backfill --demo --days 7 # load a week of simulated history to analyse
python main.py schedule --interval 60   # collect every 60 minutes (Ctrl+C to stop)

python main.py query latest
python main.py query compare --days 7
python main.py query daily --city Delhi --days 7
python main.py query trend --city Chennai
python main.py query extremes
python main.py query conditions --city Mumbai
python main.py query sql --sql "SELECT * FROM cities"

python main.py report                   # Markdown report + temperature chart in reports/
python main.py alerts
python main.py health --check-api
```
Change cities with `--cities Pune Jaipur` or `WEATHER_CITIES` in `.env`. Thresholds are in `src/config.py`.

Tip: run the scheduler in the background on Linux/Mac with `nohup python main.py schedule --interval 60 &`, or use cron: `0 * * * * cd /path/to/project && python main.py run`.

## Project structure
```
main.py            CLI entry point
src/               config, database, api_client, etl, validators, alerts, analytics, reports, monitor, scheduler
tests/             unit tests   (python -m unittest discover -s tests -t .)
data/              SQLite database (created on first run)
reports/           generated reports and charts
logs/              pipeline.log (rotating)
docs/              ARCHITECTURE.md, sample_session.txt, sample_report.md
screenshots/       sample chart
```

## Testing
```bash
python -m unittest discover -s tests -t .
```
Covers validators, transformation, API retry/auth/404 behaviour (mocked), idempotent loading, alerts, full pipeline runs (success / partial / failed / rejected), analytics, read-only SQL guard, reports, health checks and the scheduler.

## Sample output
See `docs/sample_session.txt` for a full session and `docs/sample_report.md` for a generated report.

```
✅ Run #2 SUCCESS: extracted=5 loaded=5 rejected=0 duplicates=0 new_alerts=0

     city  avg_temp  min_temp  max_temp  avg_humidity  avg_wind  readings
  Chennai      30.5      26.8      40.5          70.0       3.3        56
   Mumbai      29.4      26.5      40.3          75.0       3.1        56
```
![chart](screenshots/temperature_trend.png)

## Troubleshooting
| Problem | Fix |
|---|---|
| `API key rejected (401)` | Key wrong or not yet active (wait up to 2 h) |
| `City not found` | Check spelling; try `"City,IN"` format |
| `HTTP 429` | Free tier allows 60 calls/min; the client retries automatically |
| No chart generated | `pip install matplotlib` |
| `unable to open database file` | Run `python main.py init` from the project folder |
