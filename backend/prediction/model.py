"""Pairwise LightGBM ranking model and transparent baselines."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

BASE_FEATURES = ["grid_position", "qualifying_gap", "qualifying_gap_missing", "driver_form", "constructor_form", "circuit_form"]
EXPERIMENT_FEATURES = ["dnf_rate", "constructor_dnf_rate", "grid_finish_delta_circuit", "constructor_pace_delta", "wet_form"]
# Updated by the evaluation script only after an out-of-sample feature survives.
FEATURES = BASE_FEATURES


def baseline_scores(rows: list[dict[str, Any]], kind: str) -> np.ndarray:
    if kind == "grid":
        return -np.asarray([r["grid_position"] for r in rows], dtype=float)
    if kind == "championship":
        points = np.asarray([r.get("championship_points", 0.0) for r in rows], dtype=float)
        standings_rank = pd.Series(points).rank(method="average", ascending=False).to_numpy()
        return -standings_rank
    raise ValueError(kind)


def fit_ranker(train_rows: list[dict[str, Any]], feature_names: list[str] | None = None):
    if len(train_rows) < 20 or len({(r["season"], r["round"]) for r in train_rows}) < 3:
        return None
    try:
        import lightgbm as lgb
        feature_names = feature_names or FEATURES
        frame = pd.DataFrame(train_rows)
        frame[feature_names] = frame[feature_names].apply(pd.to_numeric, errors="coerce").astype(float)
        groups = frame.groupby(["season", "round"], sort=False).size().tolist()
        model = lgb.LGBMRanker(objective="lambdarank", n_estimators=80, learning_rate=0.04,
                               num_leaves=7, max_depth=3, min_child_samples=15,
                               reg_lambda=2.0, random_state=17, verbosity=-1)
        model.fit(frame[feature_names], frame["rank_target"], group=groups)
        return model
    except (ImportError, ValueError, TypeError):
        return None


def predict_race(rows: list[dict[str, Any]], model=None, fallback: str = "grid", scores=None,
                 feature_names: list[str] | None = None) -> list[dict[str, Any]]:
    frame = pd.DataFrame(rows)
    feature_names = feature_names or getattr(model, "feature_name_", None) or FEATURES
    frame[feature_names] = frame[feature_names].apply(pd.to_numeric, errors="coerce").astype(float)
    if scores is not None:
        scores = np.asarray(scores, dtype=float)
    elif model is None:
        scores = baseline_scores(rows, fallback)
    else:
        scores = np.asarray(model.predict(frame[feature_names]), dtype=float)
    order = np.argsort(-scores)
    ranks = np.empty(len(rows), dtype=float)
    ranks[order] = np.arange(1, len(rows) + 1)
    # Gumbel-top-k sampling is exactly equivalent to sequential Plackett-Luce draws.
    shifted = scores - np.max(scores)
    strengths = np.exp(np.clip(shifted, -20, 0))
    rng = np.random.default_rng(17)
    utilities = rng.gumbel(np.log(strengths), 1.0, size=(5000, len(rows)))
    finish = np.argsort(np.argsort(-utilities, axis=1), axis=1) + 1
    expected_positions = np.mean(finish, axis=0)
    output = []
    for i, row in enumerate(rows):
        output.append({"driver_id": row["driver_id"], "expected_position": float(expected_positions[i]),
                       "win_probability": float(np.mean(finish[:, i] == 1)),
                       "podium_probability": float(np.mean(finish[:, i] <= 3)),
                       "top10_probability": float(np.mean(finish[:, i] <= 10))})
    return output


def rank_predictions(rows: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    """Return deterministic finishing-order baselines, which make no probabilities."""
    scores = baseline_scores(rows, kind)
    order = np.argsort(-scores, kind="stable")
    positions = np.empty(len(rows), dtype=float)
    positions[order] = np.arange(1, len(rows) + 1)
    return [{"driver_id": row["driver_id"], "expected_position": float(positions[i]),
             "win_probability": None, "podium_probability": None, "top10_probability": None}
            for i, row in enumerate(rows)]


def grid_slot_predictions(rows: list[dict[str, Any]], slot_stats: dict[int, dict[str, float]],
                          global_stats: dict[str, float]) -> list[dict[str, Any]]:
    """Empirical outcome frequencies by starting grid slot using prior races only."""
    field_size = max(1, len(rows))
    output = []
    for row in rows:
        slot = int(row.get("grid_position") or 20)
        stats = slot_stats.get(slot, {"starts": 0, "wins": 0, "podiums": 0, "top10": 0, "finish_sum": 0})
        starts = stats["starts"]
        if starts:
            win = stats["wins"] / starts
            podium = stats["podiums"] / starts
            top10 = stats["top10"] / starts
            expected = stats["finish_sum"] / starts
        elif global_stats["starts"]:
            # An unobserved slot falls back to the earlier-race field frequency.
            win = global_stats["wins"] / global_stats["starts"]
            podium = global_stats["podiums"] / global_stats["starts"]
            top10 = global_stats["top10"] / global_stats["starts"]
            expected = float(slot)
        else:
            # Cold start: no historical empirical frequency exists yet.
            win, podium, top10, expected = 1 / field_size, min(3, field_size) / field_size, min(10, field_size) / field_size, float(slot)
        output.append({"driver_id": row["driver_id"], "expected_position": float(expected),
                       "win_probability": float(win), "podium_probability": float(podium),
                       "top10_probability": float(top10)})
    return output
