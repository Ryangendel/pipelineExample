"""NYC weather pipeline: tomorrow's forecast -> Markdown file, written by Claude Code.

Steps:
  1. Fetch   - pull tomorrow's official forecast from the National Weather Service
  2. Compose - hand the data to Claude Code in headless mode (`claude -p`), which
               writes the Markdown report using your existing Claude Code login
  3. Save    - write nyc_forecast_<date>.md next to this script

No API key needed; requires the `claude` CLI to be installed and logged in.

Usage:
    python3 weather_pipeline.py
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

OUTPUT_DIR = Path(__file__).resolve().parent
NYC_LAT, NYC_LON = 40.7128, -74.0060
NWS_HEADERS = {"User-Agent": "weather-pipeline-example", "Accept": "application/geo+json"}

PROMPT = """You are a weather reporting agent. The JSON on stdin is tomorrow's official
National Weather Service forecast for New York City.

Write a Markdown report and output ONLY the Markdown (no preamble, no code fences). Include:
- A title with tomorrow's date (e.g. "# NYC Weather Forecast — Tuesday, December 22, 2026")
- A 2-3 sentence summary
- A day/night table: temperature, precipitation chance, wind, conditions
- Notable hourly trends (when temperatures peak, when rain/clouds arrive, wind shifts)
- A short "What to wear / plan for" section
- A final source line: "Source: National Weather Service (api.weather.gov) · Generated {generated}"

Use only the data provided; do not invent numbers."""


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers=NWS_HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)


def fetch_forecast() -> dict:
    """Step 1: tomorrow's NWS day/night periods plus hourly detail."""
    point = _get_json(f"https://api.weather.gov/points/{NYC_LAT},{NYC_LON}")["properties"]
    periods = _get_json(point["forecast"])["properties"]["periods"]
    hourly = _get_json(point["forecastHourly"])["properties"]["periods"]

    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    keep = ("name", "startTime", "temperature", "temperatureUnit", "probabilityOfPrecipitation",
            "windSpeed", "windDirection", "shortForecast", "detailedForecast")

    def slim(p: dict) -> dict:
        out = {k: p.get(k) for k in keep if k in p}
        if isinstance(out.get("probabilityOfPrecipitation"), dict):
            out["probabilityOfPrecipitation"] = out["probabilityOfPrecipitation"].get("value")
        return out

    data = {
        "location": "New York, NY",
        "date": tomorrow,
        "periods": [slim(p) for p in periods if p["startTime"].startswith(tomorrow)],
        "hourly": [
            {k: v for k, v in slim(h).items() if k != "detailedForecast"}
            for h in hourly if h["startTime"].startswith(tomorrow)
        ],
    }
    if not data["periods"]:
        raise RuntimeError(f"NWS returned no forecast periods for {tomorrow}")
    return data


def compose_report(forecast: dict) -> str:
    """Step 2: Claude Code (headless, no tools) turns the data into Markdown."""
    if not shutil.which("claude"):
        raise RuntimeError("`claude` CLI not found on PATH")
    prompt = PROMPT.format(generated=datetime.now().strftime("%Y-%m-%d %H:%M"))
    proc = subprocess.run(
        ["claude", "-p", prompt, "--output-format", "json", "--tools", "",
         "--no-session-persistence"],
        input=json.dumps(forecast), capture_output=True, text=True, timeout=300,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"claude exited {proc.returncode}: {proc.stderr.strip() or proc.stdout.strip()}")
    result = json.loads(proc.stdout)
    if result.get("is_error"):
        raise RuntimeError(f"claude reported an error: {result.get('result')}")
    markdown = (result.get("result") or "").strip()
    if not markdown.startswith("#"):
        raise RuntimeError(f"Unexpected output from claude:\n{markdown[:500]}")
    return markdown + "\n"


def main() -> int:
    print("[1/3] Fetching NWS forecast for New York City...")
    forecast = fetch_forecast()
    print(f"      {len(forecast['periods'])} periods, {len(forecast['hourly'])} hourly readings for {forecast['date']}")

    print("[2/3] Asking Claude Code to write the report...")
    markdown = compose_report(forecast)

    path = OUTPUT_DIR / f"nyc_forecast_{forecast['date']}.md"
    path.write_text(markdown, encoding="utf-8")
    print(f"[3/3] Saved {path}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        sys.exit(f"Pipeline failed: {e}")
