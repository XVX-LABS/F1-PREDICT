"""Walk-forward out-of-sample evaluation and calibration summaries."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

import numpy as np
from scipy.stats import spearmanr

from prediction.model import baseline_scores, fit_ranker, predict_race


def walk_forward(rows: list[dict[str, Any]]) -> dict[str, Any]:
    races = defaultdict(list)
    for row in rows:
        races[(row["season"], row["round"])].append(row)
    race_keys = sorted(races)
    all_predictions, summaries = [], {}
    for index, key in enumerate(race_keys):
        current = races[key]
        history = [{**r, "rank_target": max(1, 21 - int(r["finish_position"]))}
                   for prior in race_keys[:index] for r in races[prior]]
        if not current:
            continue
        model = fit_ranker(history)
        model_preds = predict_race(current, model, fallback="grid")
        race_output = {"season": key[0], "round": key[1], "model": model_preds,
                       "model_fitted": model is not None}
        for kind in ("grid", "championship"):
            scores = baseline_scores(current, kind)
            race_output[kind] = predict_race(current, scores=scores)
        race_output["actual"] = [{"driver_id": r["driver_id"], "finish_position": r["finish_position"]} for r in current]
        all_predictions.append(race_output)
    for label in ("model", "grid", "championship"):
        summaries[label] = _metrics(all_predictions, label)
    model_corr = summaries["model"]["spearman_rank_correlation"]
    grid_corr = summaries["grid"]["spearman_rank_correlation"]
    return {"metrics": summaries, "predictions": all_predictions,
            "warmup_grid_races": sum(not race["model_fitted"] for race in all_predictions),
            "beats_grid": model_corr is not None and grid_corr is not None and model_corr > grid_corr}


def _metrics(predictions, label):
    corrs, top3, log_losses, briers = [], [], [], []
    calibration = defaultdict(lambda: [0.0, 0.0, 0])
    for race in predictions:
        actual = {x["driver_id"]: x["finish_position"] for x in race["actual"]}
        pred = {x["driver_id"]: x for x in race[label]}
        ids = [d for d in actual if d in pred]
        if len(ids) < 3:
            continue
        corrs.append(float(spearmanr([actual[d] for d in ids], [pred[d]["expected_position"] for d in ids]).statistic))
        expected_top = sorted(ids, key=lambda d: pred[d]["expected_position"])[:3]
        actual_top = sorted(ids, key=lambda d: actual[d])[:3]
        top3.append(len(set(expected_top) & set(actual_top)) / 3)
        winner = next((d for d in ids if actual[d] == 1), None)
        if winner:
            probabilities = np.array([pred[d]["win_probability"] for d in ids], dtype=float)
            probabilities = probabilities / probabilities.sum() if probabilities.sum() else np.full(len(ids), 1 / len(ids))
            p = max(1e-9, min(1.0, float(probabilities[ids.index(winner)])))
            log_losses.append(-float(np.log(p)))
            briers.append(float(np.sum((probabilities - np.array([float(d == winner) for d in ids])) ** 2)))
            for d, prob in zip(ids, probabilities):
                y = 1.0 if d == winner else 0.0
                bucket = min(9, int(prob * 10))
                calibration[bucket][0] += float(prob)
                calibration[bucket][1] += y
                calibration[bucket][2] += 1
    return {"races": len(corrs), "spearman_rank_correlation": _avg(corrs), "top3_hit_rate": _avg(top3),
            "winner_log_loss": _avg(log_losses), "winner_brier_score": _avg(briers),
            "calibration_curve": [{"bin": k, "count": v[2], "mean_predicted": v[0] / v[2], "observed_rate": v[1] / v[2]} for k, v in sorted(calibration.items())]}


def _avg(values):
    return float(np.mean(values)) if values else None


