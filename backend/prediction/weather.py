"""Historical race-day rainfall lookup and cache for Open-Meteo Archive API."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = Path(os.getenv("F1_PREDICTION_CACHE", str(ROOT / "backend/cache/prediction_raw")))
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
_LAST_REQUEST_AT = 0.0
logger = logging.getLogger(__name__)


def historical_rain_sum(latitude: float, longitude: float, race_date: str) -> float | None:
    """Return ERA5 daily rain total in mm; None means the archive response lacks a value."""
    key = f"open-meteo-era5-rain:{latitude:.5f}:{longitude:.5f}:{race_date}"
    cache_file = CACHE_DIR / f"open-meteo-{hashlib.sha256(key.encode()).hexdigest()}.json"
    if cache_file.exists():
        payload = json.loads(cache_file.read_text(encoding="utf-8"))
    else:
        params = urllib.parse.urlencode({
            "latitude": latitude,
            "longitude": longitude,
            "start_date": race_date,
            "end_date": race_date,
            "daily": "rain_sum",
            "timezone": "auto",
            "models": "era5",
        })
        global _LAST_REQUEST_AT
        delay = 0.12 - (time.monotonic() - _LAST_REQUEST_AT)
        if delay > 0:
            time.sleep(delay)
        request = urllib.request.Request(f"{ARCHIVE_URL}?{params}", headers={"User-Agent": "F1-Predict research pipeline"})
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read())
        _LAST_REQUEST_AT = time.monotonic()
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        # Store the raw response for reproducibility and to avoid repeat API requests.
        cache_file.write_text(json.dumps(payload), encoding="utf-8")
    try:
        values = payload.get("daily", {}).get("rain_sum", [])
        value = values[0] if values else None
        return float(value) if value is not None else None
    except (AttributeError, TypeError, ValueError):
        return None


def _coordinates(race: dict[str, Any]) -> tuple[float, float] | None:
    latitude, longitude = race.get("latitude"), race.get("longitude")
    if latitude is None or longitude is None:
        circuit = (race.get("schedule", {}).get("Circuit", {}) or {})
        location = circuit.get("Location", {}) or {}
        latitude, longitude = location.get("lat"), location.get("long")
    try:
        return float(latitude), float(longitude)
    except (TypeError, ValueError):
        return None


def add_historical_rain_flags(seasons: list[dict[str, Any]]) -> dict[str, int]:
    """Attach a rain-day boolean to completed events; return coverage counts."""
    counts = {"covered": 0, "missing": 0, "wet": 0}
    for season in seasons:
        for race in season["races"]:
            if not race.get("results"):
                continue
            coordinates = _coordinates(race)
            try:
                rain_sum = historical_rain_sum(*coordinates, race["date"]) if coordinates and race.get("date") else None
            except Exception as error:
                logger.warning("Historical weather unavailable for %s round %s: %s", season.get("season"), race.get("round"), error)
                rain_sum = None
            if rain_sum is None:
                counts["missing"] += 1
                continue
            race["wet"] = rain_sum > 0.0
            race["race_day_rain_mm"] = rain_sum
            counts["covered"] += 1
            counts["wet"] += int(race["wet"])
    return counts
