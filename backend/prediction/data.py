"""Fetch and cache raw Jolpica/FastF1 responses for prediction data."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import date
from pathlib import Path
from typing import Any

from data.jolpica_client import jolpica_client

CACHE_DIR = Path(os.getenv("F1_PREDICTION_CACHE", str(Path(__file__).resolve().parents[2] / "backend/cache/prediction_raw")))


def _cached(key: str, fetch, refresh: bool = False):
    path = CACHE_DIR / f"{hashlib.sha256(key.encode()).hexdigest()}.json"
    if path.exists() and not refresh:
        return json.loads(path.read_text(encoding="utf-8"))
    value = fetch()
    if value is None:
        return None
    if not value:  # Empty client results often signal upstream failure; don't persist as valid data.
        return []
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, default=str), encoding="utf-8")
    return value


def _fastf1_results(year: int, round_num: int) -> list[dict[str, Any]]:
    from data.fastf1_client import fastf1_client

    session = fastf1_client.get_session_laps(year, round_num, "R")
    if session is None:
        return []
    try:
        return json.loads(session.results.reset_index().to_json(orient="records", date_format="iso"))
    except Exception:
        return []


def _unwrap(payload, collection: str) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        return []
    data = payload.get("MRData", payload.get("data", payload))
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        return []
    table = data.get("RaceTable", data)
    races = table.get("Races", []) if isinstance(table, dict) else []
    if races:
        if collection == "schedule":
            return races
        first = races[0]
        key = {"results": "Results", "qualifying": "QualifyingResults"}.get(collection, "")
        if key and key in first:
            return first[key]
        # Jolpica client wrapper can also return the Race object directly.
        return [first]
    for key in ("Races", "Results", "QualifyingResults", collection):
        if isinstance(data.get(key), list):
            return data[key]
    return []


def _fetch_calendar(year: int):
    return _cached(f"schedule:{year}", lambda: jolpica_client.get_calendar(year))


def load_qualifying(season: int, round_num: int, refresh: bool = True) -> list[dict[str, Any]]:
    raw = _cached(f"qualifying:{season}:{round_num}",
                  lambda: jolpica_client.get_qualifying_results(season, round_num), refresh=refresh)
    return _unwrap(raw, "qualifying")


def load_seasons(start_year: int = 2018, today: date | None = None, refresh_current: bool = False) -> list[dict[str, Any]]:
    """Return completed races plus future current-season schedule entries if refresh is requested."""
    today = today or date.today()
    seasons = []
    last_year = today.year + (1 if refresh_current else 0)
    for year in range(start_year, last_year + 1):
        refresh_schedule = refresh_current and year >= today.year
        schedule_payload = _cached(f"schedule:{year}", lambda y=year: jolpica_client.get_calendar(y), refresh=refresh_schedule)
        schedule = _unwrap(schedule_payload, "schedule")
        races = []
        for item in schedule:
            race = item.get("race", item) if isinstance(item, dict) else {}
            if not isinstance(race, dict):
                continue
            round_num = int(race.get("round", 0) or 0)
            race_date = str(race.get("date", ""))[:10]
            if not round_num or not race_date:
                continue
            circuit = race.get("Circuit", race.get("circuit", {})) or {}
            circuit_id = circuit.get("circuitId", "") if isinstance(circuit, dict) else str(circuit)
            is_future = race_date > today.isoformat()
            if is_future:
                if refresh_current and year >= today.year:
                    races.append({"season": year, "round": round_num, "date": race_date, "circuit": circuit_id,
                                  "schedule": race, "results": [], "qualifying": []})
                continue
            raw_results = _cached(f"results:{year}:{round_num}", lambda y=year, r=round_num: jolpica_client.get_race_results(y, r))
            results = _unwrap(raw_results, "results")
            if not results and raw_results == []:
                results = _cached(f"fastf1:{year}:{round_num}:R", lambda y=year, r=round_num: _fastf1_results(y, r))
            qraw = _cached(f"qualifying:{year}:{round_num}", lambda y=year, r=round_num: jolpica_client.get_qualifying_results(y, r))
            qualifying = _unwrap(qraw, "qualifying")
            if results:
                races.append({"season": year, "round": round_num, "date": race_date, "circuit": circuit_id,
                              "schedule": race, "results": results, "qualifying": qualifying})
        if races:
            seasons.append({"season": year, "races": sorted(races, key=lambda r: r["round"])})
    return seasons
