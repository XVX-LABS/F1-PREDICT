"""Pairwise LightGBM ranking model and transparent baselines."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

FEATURES = ["grid_position", "qualifying_gap", "driver_form", "constructor_form", "circuit_form", "dnf_rate"]


def baseline_scores(rows: list[dict[str, Any]], kind: str) -> np.ndarray:
    if kind == "grid":
        return -np.asarray([r["grid_position"] for r in rows], dtype=float)
    if kind == "championship":
        points = np.asarray([r.get("championship_points", 0.0) for r in rows], dtype=float)
        standings_rank = pd.Series(points).rank(method="average", ascending=False).to_numpy()
        return -standings_rank
    raise ValueError(kind)


def fit_ranker(train_rows: list[dict[str, Any]]):
    if len(train_rows) < 20 or len({(r["season"], r["round"]) for r in train_rows}) < 3:
        return None
    try:
        import lightgbm as lgb
        frame = pd.DataFrame(train_rows)
        frame[FEATURES] = frame[FEATURES].apply(pd.to_numeric, errors="coerce").astype(float)
        groups = frame.groupby(["season", "round"], sort=False).size().tolist()
        model = lgb.LGBMRanker(objective="lambdarank", n_estimators=80, learning_rate=0.04,
                               num_leaves=7, max_depth=3, min_child_samples=15,
                               reg_lambda=2.0, random_state=17, verbosity=-1)
        model.fit(frame[FEATURES], frame["rank_target"], group=groups)
        return model
    except (ImportError, ValueError, TypeError):
        return None


def predict_race(rows: list[dict[str, Any]], model=None, fallback: str = "grid", scores=None) -> list[dict[str, Any]]:
    frame = pd.DataFrame(rows)
    frame[FEATURES] = frame[FEATURES].apply(pd.to_numeric, errors="coerce").astype(float)
    if scores is not None:
        scores = np.asarray(scores, dtype=float)
    elif model is None:
        scores = baseline_scores(rows, fallback)
    else:
        scores = np.asarray(model.predict(frame[FEATURES]), dtype=float)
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
