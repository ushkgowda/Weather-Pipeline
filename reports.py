"""Automated report generation (Markdown + chart) including alert summary and pipeline stats."""
import logging
from datetime import datetime
from pathlib import Path

import pandas as pd

from . import analytics
from .config import REPORT_DIR

log = logging.getLogger(__name__)


def _md_table(df):
    if df is None or df.empty:
        return "_No data._\n"
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, row in df.iterrows():
        lines.append("| " + " | ".join("" if pd.isna(v) else str(v) for v in row) + " |")
    return "\n".join(lines) + "\n"


def make_temperature_chart(conn, days, out_dir):
    """Line chart of daily average temperature per city. Returns path or None."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        log.warning("matplotlib not installed - chart skipped")
        return None
    df = analytics.all_cities_daily(conn, days)
    if df.empty:
        return None
    pivot = df.pivot(index="day", columns="city", values="avg_temp")
    fig, ax = plt.subplots(figsize=(9, 4.5))
    pivot.plot(ax=ax, marker="o")
    ax.set_title(f"Daily average temperature - last {days} days")
    ax.set_ylabel("°C")
    ax.set_xlabel("")
    ax.grid(alpha=0.3)
    ax.legend(title="")
    fig.tight_layout()
    path = Path(out_dir) / f"temperature_trend_{datetime.now():%Y%m%d}.png"
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path


def pipeline_stats(conn, last_n=20):
    return pd.read_sql_query(
        """SELECT status, COUNT(*) AS runs, SUM(records_loaded) AS loaded, SUM(records_rejected) AS rejected
           FROM (SELECT * FROM pipeline_runs ORDER BY run_id DESC LIMIT ?) GROUP BY status""", conn, params=(last_n,))


def generate_report(conn, days=7, out_dir=REPORT_DIR):
    """Write a Markdown report (and chart) and return (report_path, chart_path)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    chart = make_temperature_chart(conn, days, out_dir)
    total = conn.execute("SELECT COUNT(*) FROM weather_data").fetchone()[0]
    ncities = conn.execute("SELECT COUNT(*) FROM cities").fetchone()[0]
    compare = analytics.compare_cities(conn, days)

    parts = [f"# Weather Report - last {days} days",
             f"_Generated {datetime.now():%Y-%m-%d %H:%M}_\n",
             f"**Cities tracked:** {ncities}  |  **Total readings in database:** {total}\n"]
    if not compare.empty:
        hottest, coldest = compare.iloc[0], compare.iloc[-1]
        parts.append(f"**Highlights:** {hottest['city']} was the warmest city on average ({hottest['avg_temp']}°C); "
                     f"{coldest['city']} was the coolest ({coldest['avg_temp']}°C).\n")
    parts += ["## Latest conditions", _md_table(analytics.latest_by_city(conn)),
              "## City comparison", _md_table(compare),
              "## Extreme readings", _md_table(analytics.extremes(conn, days)),
              "## Weather conditions", _md_table(analytics.condition_distribution(conn, days=days)),
              "## Recent alerts", _md_table(analytics.recent_alerts(conn, 10)),
              "## Pipeline health (last 20 runs)", _md_table(pipeline_stats(conn))]
    if chart:
        parts.append(f"## Chart\n![Temperature trend]({chart.name})\n")
    path = out_dir / f"weather_report_{datetime.now():%Y%m%d_%H%M}.md"
    path.write_text("\n".join(parts), encoding="utf-8")
    log.info("Report written to %s", path)
    return path, chart
