"""Build pre-event features, updating history only after each race's feature rows."""
from __future__ import annotations

from collections import defaultdict, deque
import math
from typing import Any

POINTS = {1: 25, 2: 18, 3: 15, 4: 12, 5: 10, 6: 8, 7: 6, 8: 4, 9: 2, 10: 1}


def build_feature_rows(seasons: list[dict[str, Any]], form_window: int = 5) -> list[dict[str, Any]]:
    races = sorted((r for s in seasons for r in s["races"]), key=lambda r: (r["date"], r["season"], r["round"]))
    driver_form, constructor_form = defaultdict(lambda: deque(maxlen=form_window)), defaultdict(lambda: deque(maxlen=form_window))
    circuit_form, dnf = defaultdict(list), defaultdict(lambda: deque(maxlen=form_window))
    driver_points, constructor_points = defaultdict(float), defaultdict(float)
    driver_constructor = {}
    rows = []
    for race in races:
        results, qualifying = _by_driver(race)
        pole = next((entry for entry in qualifying.values() if entry["grid"] == 1), None)
        pole_time = _qualifying_time(pole["raw"]) if pole else None
        for driver_id, q in qualifying.items():
            result = results.get(driver_id, {})
            # Constructor assignment comes from the qualifying entry or prior history,
            # never from the target race result row.
            constructor_id = q.get("constructor_id", "") or driver_constructor.get(driver_id, "")
            old_form = list(driver_form[driver_id])
            team_form = list(constructor_form[constructor_id]) if constructor_id else []
            circuit_history = circuit_form[(driver_id, race["circuit"])]
            time = _qualifying_time(q["raw"])
            rows.append({
                "season": race["season"], "round": race["round"], "date": race["date"], "circuit": race["circuit"],
                "driver_id": driver_id, "constructor_id": constructor_id,
                "grid_position": float(q["grid"] or 20),
                "qualifying_gap": max(0.0, time - pole_time) if time is not None and pole_time is not None
                                  and math.isfinite(time) and math.isfinite(pole_time) else None,
                "driver_form": _mean(old_form, 15.0), "constructor_form": _mean(team_form, 15.0),
                "circuit_form": _mean(circuit_history[-form_window:], 15.0),
                "dnf_rate": _mean(list(dnf[driver_id]), 0.2),
                "championship_points": driver_points[driver_id],
                "constructor_points": constructor_points[constructor_id] if constructor_id else 0.0,
                "finish_position": result.get("position", 21),
                "is_dnf": result.get("is_dnf", 1),
            })
        # Target race outcomes are incorporated only after every feature row is built.
        constructor_race_positions = defaultdict(list)
        for driver_id, result in results.items():
            pos = result["position"]
            constructor_id = result["constructor_id"]
            driver_form[driver_id].append(pos)
            circuit_form[(driver_id, race["circuit"])].append(pos)
            dnf[driver_id].append(result["is_dnf"])
            driver_points[driver_id] += POINTS.get(pos, 0)
            if constructor_id:
                driver_constructor[driver_id] = constructor_id
                constructor_race_positions[constructor_id].append(pos)
                constructor_points[constructor_id] += POINTS.get(pos, 0)
        for constructor_id, positions in constructor_race_positions.items():
            constructor_form[constructor_id].append(_mean(positions, 15.0))
    return rows


def _by_driver(race):
    results = {}
    for raw in race.get("results", []):
        driver = raw.get("driver", raw.get("Driver", {})) or {}
        driver_id = str(driver.get("driverId") or raw.get("driverId") or "")
        if not driver_id:
            continue
        pos = _int(raw.get("position"), 21)
        status = str(raw.get("status", "")).lower()
        constructor = raw.get("constructor", raw.get("Constructor", {})) or {}
        results[driver_id] = {"position": pos, "constructor_id": str(constructor.get("constructorId", raw.get("constructorId", ""))),
                              "is_dnf": int(pos >= 21 or not (status.startswith("finished") or status.startswith("+")))}
    qualifying = {}
    for raw in race.get("qualifying", []):
        driver = raw.get("driver", raw.get("Driver", {})) or {}
        driver_id = str(driver.get("driverId") or raw.get("driverId") or "")
        if driver_id:
            constructor = raw.get("constructor", raw.get("Constructor", {})) or {}
            qualifying[driver_id] = {"grid": _int(raw.get("position"), 20), "raw": raw,
                                     "constructor_id": str(constructor.get("constructorId", ""))}
    return results, qualifying


def _int(value, fallback):
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


def _mean(values, fallback):
    return sum(values) / len(values) if values else fallback


def _qualifying_time(entry):
    if not entry:
        return None
    for field in ("Q3", "Q2", "Q1"):
        parsed = _parse_time(entry.get(field))
        if parsed is not None:
            return parsed
    return None


def _parse_time(value):
    if not value:
        return None
    try:
        parts = str(value).split(":")
        return sum(float(p) * 60 ** (len(parts) - i - 1) for i, p in enumerate(parts))
    except (TypeError, ValueError):
        return None
