"""Load Jolpica CSV dumps and cached incremental race data for predictions."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import zipfile
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from data.jolpica_client import jolpica_client

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = Path(os.getenv("F1_PREDICTION_CACHE", str(ROOT / "backend/cache/prediction_raw")))
DUMP_DIR = Path(os.getenv("F1_JOLPICA_DUMP_DIR", str(ROOT / "backend/cache/jolpica_dump")))
DUMP_INFO_URL = "https://api.jolpi.ca/data/dumps/download/"
_FASTF1_WEATHER_UNAVAILABLE = False
_FASTF1_QUALIFYING_ATTEMPTS = 0
_FASTF1_QUALIFYING_LIMIT = int(os.getenv("F1_FASTF1_QUALIFYING_SESSION_LIMIT", "40"))


def _cached(key: str, fetch, refresh: bool = False):
    path = CACHE_DIR / f"{hashlib.sha256(key.encode()).hexdigest()}.json"
    if path.exists() and not refresh:
        return json.loads(path.read_text(encoding="utf-8"))
    value = fetch()
    if value is None:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, default=str), encoding="utf-8")
    return value


def _raw_api(key: str, fetch, refresh: bool = False):
    """Persist successful raw API payloads; retain normal rate limiting in JolpicaClient."""
    path = CACHE_DIR / f"{hashlib.sha256(key.encode()).hexdigest()}.json"
    if path.exists() and not refresh:
        return json.loads(path.read_text(encoding="utf-8"))
    value = fetch()
    if value is None or value == []:
        return value
    path.parent.mkdir(parents=True, exist_ok=True)
    raw_response = jolpica_client.last_raw_response or value
    path.write_text(json.dumps(raw_response, default=str), encoding="utf-8")
    return value


def _download_dump() -> Path:
    """Fetch the delayed public CSV dump and verify its advertised SHA-256."""
    DUMP_DIR.mkdir(parents=True, exist_ok=True)
    info_path = DUMP_DIR / "dump_info.json"
    # Recheck metadata on each run so an old delayed dump is incrementally refreshed.
    request = urllib.request.Request(DUMP_INFO_URL, headers={"User-Agent": "F1-Predict non-commercial research"})
    with urllib.request.urlopen(request, timeout=60) as response:
        info = json.loads(response.read())
    info_path.write_text(json.dumps(info, indent=2), encoding="utf-8")
    dump = info.get("delayed_dumps", {}).get("csv")
    if not dump:
        raise RuntimeError("Jolpica has no delayed CSV dump available; configure F1_JOLPICA_DUMP_DIR with a dump.")
    digest = str(dump.get("file_hash", ""))
    target = DUMP_DIR / f"jolpica-{digest or 'delayed'}.zip"
    if not target.exists():
        request = urllib.request.Request(str(dump["download_url"]), headers={"User-Agent": "F1-Predict non-commercial research"})
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                payload = response.read()
        except Exception:
            # On the first run of a new season, public dump metadata may not yet
            # expose a delayed copy. The latest route is still appropriate after
            # the 14-day delay has elapsed.
            uploaded = datetime.fromisoformat(str(dump.get("uploaded_at", "")).replace("Z", "+00:00"))
            if datetime.now(timezone.utc) - uploaded < timedelta(days=14):
                raise
            delayed_request = urllib.request.Request("https://api.jolpi.ca/data/dumps/download/latest/?dump_type=csv",
                headers={"User-Agent": "F1-Predict non-commercial research"})
            with urllib.request.urlopen(delayed_request, timeout=120) as response:
                payload = response.read()
        if digest and hashlib.sha256(payload).hexdigest() != digest:
            raise RuntimeError("Downloaded Jolpica dump SHA-256 did not match its metadata.")
        target.write_bytes(payload)
    return target


def _read_dump() -> dict[str, list[dict[str, str]]]:
    """Read named CSV members from the delayed Jolpica dump without importing it into a DB."""
    wanted_tables = {"season", "round", "circuit", "driver", "team", "session", "sessionentry", "roundentry", "teamdriver"}
    configured = os.getenv("F1_JOLPICA_DUMP_DIR")
    if configured:
        candidates = list(Path(configured).glob("*.zip"))
        if not candidates:
            candidates = list(Path(configured).glob("*.csv"))
    else:
        candidates = []
        if DUMP_DIR.exists():
            info_path = DUMP_DIR / "dump_info.json"
            if info_path.exists():
                info = json.loads(info_path.read_text(encoding="utf-8"))
                dump_hash = info.get("delayed_dumps", {}).get("csv", {}).get("file_hash")
                if dump_hash:
                    current = DUMP_DIR / f"jolpica-{dump_hash}.zip"
                    if current.exists():
                        candidates = [current]
            if not candidates:
                candidates = sorted([*DUMP_DIR.glob("*.zip"), *DUMP_DIR.glob("*.csv")],
                                    key=lambda path: path.stat().st_mtime, reverse=True)
                if candidates and candidates[0].suffix.lower() == ".zip":
                    candidates = candidates[:1]
    if not candidates:
        candidates = [_download_dump()]
    data: dict[str, list[dict[str, str]]] = {}
    for source in candidates:
        if source.suffix.lower() == ".csv":
            table = source.stem.lower().rsplit("_", 1)[-1]
            if table not in wanted_tables:
                continue
            with source.open(newline="", encoding="utf-8-sig") as file:
                data[table] = list(csv.DictReader(file))
            continue
        with zipfile.ZipFile(source) as archive:
            for name in archive.namelist():
                if not name.lower().endswith(".csv"):
                    continue
                stem = Path(name).stem.lower()
                table = stem.rsplit("_", 1)[-1]
                if table not in wanted_tables:
                    continue
                with archive.open(name) as raw:
                    import io
                    data[table] = list(csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")))
    return data


def _table(tables: dict[str, list[dict[str, str]]], *names: str) -> list[dict[str, str]]:
    for name in names:
        if name.lower() in tables:
            return tables[name.lower()]
        for key, rows in tables.items():
            if key.rsplit("_", 1)[-1] == name.lower():
                return rows
    return []


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _unwrap(payload, collection: str) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        return []
    data = payload.get("MRData", payload.get("data", payload))
    table = data.get("RaceTable", data) if isinstance(data, dict) else {}
    races = table.get("Races", []) if isinstance(table, dict) else []
    if races:
        if collection == "schedule":
            return races
        first = races[0]
        key = {"results": "Results", "qualifying": "QualifyingResults"}.get(collection, "")
        return first.get(key, []) if key else [first]
    return []


def _dump_seasons(start_year: int, end_year: int) -> dict[int, dict[int, dict[str, Any]]]:
    tables = _read_dump()
    rounds = _table(tables, "round")
    circuits = {row.get("id"): row for row in _table(tables, "circuit")}
    drivers = {row.get("id"): row for row in _table(tables, "driver")}
    teams = {row.get("id"): row for row in _table(tables, "team")}
    sessions = _table(tables, "session")
    session_entries = _table(tables, "sessionentry")
    round_entries = {row.get("id"): row for row in _table(tables, "roundentry")}
    team_drivers = {row.get("id"): row for row in _table(tables, "teamdriver")}
    seasons = {row.get("id"): _int(row.get("year")) for row in _table(tables, "season")}
    race_index: dict[int, dict[int, dict[str, Any]]] = {}
    round_ids: dict[str, dict[str, int]] = {}
    for race in rounds:
        season_id = race.get("season_id")
        year = seasons.get(season_id, 0)
        if not start_year <= year <= end_year:
            continue
        round_num = _int(race.get("number"))
        circuit = circuits.get(race.get("circuit_id"), {})
        race_index.setdefault(year, {})[round_num] = {
            "season": year, "round": round_num, "date": race.get("date", "")[:10],
            "circuit": circuit.get("reference", circuit.get("name", "")),
            "schedule": {**race, "Circuit": {"circuitId": circuit.get("reference", ""), "circuitName": circuit.get("name", "")}},
            "results": [], "qualifying": [],
        }
        round_ids[race["id"]] = {"season": year, "round": round_num}
    session_by_id = {session.get("id"): session for session in sessions}
    qualifying_by_event_driver: dict[tuple[int, int, str], dict[str, Any]] = {}
    for row in session_entries:
        session = session_by_id.get(row.get("session_id"), {})
        race_key = round_ids.get(session.get("round_id", ""))
        if not race_key:
            continue
        race = race_index[race_key["season"]][race_key["round"]]
        round_entry = round_entries.get(row.get("round_entry_id"), {})
        team_driver = team_drivers.get(round_entry.get("team_driver_id"), {})
        driver = drivers.get(team_driver.get("driver_id"), {})
        team = teams.get(team_driver.get("team_id"), {})
        driver_ref = driver.get("reference", "")
        if not driver_ref:
            continue
        converted = {"driver": {"driverId": driver_ref, "code": driver.get("abbreviation", ""),
                                 "givenName": driver.get("forename", ""), "familyName": driver.get("surname", "")},
                     "constructor": {"constructorId": team.get("reference", ""), "name": team.get("name", "")},
                     "position": row.get("position") or row.get("position_order") or "20",
                     "grid": row.get("grid") or "",
                     "status": row.get("detail") or ("Finished" if row.get("is_classified") == "t" else "Retired")}
        if session.get("type") == "R":
            converted["position"] = row.get("position") or "20"
            race["results"].append(converted)
        elif session.get("type") in {"Q1", "Q2", "Q3", "QO", "QA"}:
            key = (race_key["season"], race_key["round"], driver_ref)
            qrow = qualifying_by_event_driver.setdefault(key, {**converted, "Q1": "", "Q2": "", "Q3": ""})
            qrow["position"] = row.get("position") or "20"
            segment = session["type"] if session["type"] in {"Q1", "Q2", "Q3"} else "Q3"
            qrow[segment] = row.get("time", "")
            if row.get("time"):
                qrow["time_source"] = "jolpica_dump"
    for (year, round_num, _), qrow in qualifying_by_event_driver.items():
        event = race_index[year][round_num]
        result_by_id = {row["driver"]["driverId"]: row for row in event["results"]}
        result = result_by_id.get(qrow["driver"]["driverId"], {})
        qrow["grid"] = result.get("grid") or qrow["position"]
        event["qualifying"].append(qrow)
    return race_index


def _fastf1_qualifying_timing(year: int, round_num: int) -> dict[str, dict[str, Any]]:
    """Use FastF1 lap data for qualifying time gaps absent from the Jolpica CSV dump."""
    global _FASTF1_QUALIFYING_ATTEMPTS
    import pandas as pd
    from data.fastf1_client import fastf1_client

    timing_cache = CACHE_DIR / f"fastf1-qualifying-v2-{year}-{round_num}.json"
    if timing_cache.exists():
        return json.loads(timing_cache.read_text(encoding="utf-8"))
    if fastf1_client.rate_limited or _FASTF1_QUALIFYING_ATTEMPTS >= _FASTF1_QUALIFYING_LIMIT:
        return {}
    _FASTF1_QUALIFYING_ATTEMPTS += 1
    session = fastf1_client.get_session_laps(year, round_num, "Q", include_telemetry=False)
    if session is None:
        timing_cache.parent.mkdir(parents=True, exist_ok=True)
        timing_cache.write_text("{}", encoding="utf-8")
        return {}
    if getattr(session, "results", None) is None:
        timing_cache.parent.mkdir(parents=True, exist_ok=True)
        timing_cache.write_text("{}", encoding="utf-8")
        return {}
    try:
        results = session.results
        timing: dict[str, dict[str, Any]] = {}
        for _, result in results.iterrows():
            code = str(result.get("Abbreviation", "")).strip().lower()
            if not code:
                continue
            best = None
            for segment in ("Q3", "Q2", "Q1"):
                candidate = result.get(segment)
                if candidate is not None and not pd.isna(candidate):
                    best = candidate
                    break
            if best is not None and hasattr(best, "total_seconds"):
                seconds = float(best.total_seconds())
                if math.isfinite(seconds):
                    timing[code] = {"best_seconds": seconds}
        timing_cache.parent.mkdir(parents=True, exist_ok=True)
        timing_cache.write_text(json.dumps(timing), encoding="utf-8")
        return timing
    except Exception:
        timing_cache.parent.mkdir(parents=True, exist_ok=True)
        timing_cache.write_text("{}", encoding="utf-8")
        return {}


def _fastf1_race_wet(year: int, round_num: int) -> bool | None:
    """Return observed rainfall from the race session, or None when unavailable."""
    global _FASTF1_WEATHER_UNAVAILABLE
    from data.fastf1_client import fastf1_client

    cache = CACHE_DIR / f"fastf1-race-weather-v1-{year}-{round_num}.json"
    if cache.exists():
        cached = json.loads(cache.read_text(encoding="utf-8"))
        if cached.get("available") is False:
            _FASTF1_WEATHER_UNAVAILABLE = True
        return cached.get("wet")
    if fastf1_client.rate_limited or _FASTF1_WEATHER_UNAVAILABLE:
        return None
    weather = fastf1_client.get_race_weather(year, round_num)
    if weather is None or not hasattr(weather, "columns") or "Rainfall" not in weather.columns or weather.empty:
        _FASTF1_WEATHER_UNAVAILABLE = True
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"available": False}), encoding="utf-8")
        return None
    wet = bool(weather["Rainfall"].fillna(False).astype(bool).any())
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"available": True, "wet": wet}), encoding="utf-8")
    return wet


def _add_fastf1_wet_flags(seasons: list[dict[str, Any]]) -> None:
    for season in seasons:
        for race in season["races"]:
            if race.get("results"):
                wet = _fastf1_race_wet(season["season"], race["round"])
                if wet is not None:
                    race["wet"] = wet


def _add_fastf1_qualifying_gaps(seasons: list[dict[str, Any]]) -> None:
    for season in seasons:
        for race in season["races"]:
            by_driver = {}
            for row in race.get("qualifying", []):
                driver = row.get("driver", row.get("Driver", {})) or {}
                driver_id = driver.get("code") or driver.get("driverId") or ""
                has_dump_time = any(row.get(segment) not in (None, "") for segment in ("Q1", "Q2", "Q3"))
                if driver_id and not has_dump_time:
                    by_driver[str(driver_id).lower()] = row
            if not by_driver:
                continue
            timing = _fastf1_qualifying_timing(season["season"], race["round"])
            if not timing:
                continue
            for driver_code, row in by_driver.items():
                item = timing.get(driver_code)
                if item:
                    # Encode real lap time as Q3; feature extraction chooses the
                    # driver's best completed qualifying segment.
                    row["Q3"] = item["best_seconds"]
                    row["Q1"] = ""
                    row["Q2"] = ""
                    row["time_source"] = "fastf1"


def load_qualifying(season: int, round_num: int, refresh: bool = True) -> list[dict[str, Any]]:
    raw = _raw_api(f"qualifying:{season}:{round_num}", lambda: jolpica_client.get_qualifying_results(season, round_num), refresh=refresh)
    return _unwrap(raw, "qualifying")


def load_seasons(start_year: int = 2018, today: date | None = None, refresh_current: bool = False,
                 include_qualifying_timing: bool = True, include_weather: bool = True) -> list[dict[str, Any]]:
    """Load historic events from the Jolpica dump; use API only for current incrementals and schedule."""
    today = today or date.today()
    current_year = today.year
    seasons = _dump_seasons(start_year, current_year)
    for year, round_map in seasons.items():
        for round_num, race in list(round_map.items()):
            if race["date"] > today.isoformat() or not race["results"]:
                del round_map[round_num]
    # The API is used only for current/upcoming schedules and post-dump race increments.
    schedule_years = [current_year, current_year + 1] if refresh_current else [current_year]
    for schedule_year in schedule_years:
        schedule_raw = _raw_api(f"schedule:{schedule_year}", lambda y=schedule_year: jolpica_client.get_calendar(y), refresh=refresh_current)
        schedule = _unwrap(schedule_raw, "schedule")
        for item in schedule:
            round_num = _int(item.get("round"))
            race_date = str(item.get("date", ""))[:10]
            if not round_num or not race_date:
                continue
            if race_date > today.isoformat():
                if refresh_current:
                    circuit = item.get("Circuit", {}) or {}
                    seasons.setdefault(schedule_year, {})[round_num] = {"season": schedule_year, "round": round_num,
                        "date": race_date, "circuit": circuit.get("circuitId", ""), "schedule": item,
                        "results": [], "qualifying": []}
                continue
            if schedule_year != current_year:
                continue
            present = seasons.setdefault(current_year, {}).get(round_num)
            if present and present["results"]:
                continue
            raw_results = _raw_api(f"results:{current_year}:{round_num}", lambda y=current_year, r=round_num: jolpica_client.get_race_results(y, r), refresh=refresh_current)
            results = _unwrap(raw_results, "results")
            if results:
                qualifying_raw = _raw_api(f"qualifying:{current_year}:{round_num}", lambda y=current_year, r=round_num: jolpica_client.get_qualifying_results(y, r), refresh=refresh_current)
                seasons[current_year][round_num] = {"season": current_year, "round": round_num, "date": race_date,
                    "circuit": (item.get("Circuit", {}) or {}).get("circuitId", ""), "schedule": item,
                    "results": results, "qualifying": _unwrap(qualifying_raw, "qualifying")}
            elif present is None:
                seasons[current_year].pop(round_num, None)
    output = [{"season": year, "races": sorted(races.values(), key=lambda race: race["round"])}
              for year, races in sorted(seasons.items()) if races]
    if include_qualifying_timing:
        _add_fastf1_qualifying_gaps(output)
    if include_weather:
        _add_fastf1_wet_flags(output)
    return output
