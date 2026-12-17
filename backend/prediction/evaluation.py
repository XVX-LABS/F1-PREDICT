"""Walk-forward evaluation, historical grid-slot probabilities, and feature trials."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

import numpy as np
from scipy.stats import spearmanr

from prediction.model import BASE_FEATURES, EXPERIMENT_FEATURES, baseline_scores, fit_ranker, grid_slot_predictions, predict_race


def walk_forward(rows: list[dict[str, Any]], feature_names: list[str] | None = None) -> dict[str, Any]:
    feature_names = feature_names or BASE_FEATURES
    races = defaultdict(list)
    for row in rows:
        races[(row["season"], row["round"])].append(row)
    race_keys = sorted(races)
    all_predictions, summaries = [], {}
    slot_stats: dict[int, dict[str, float]] = {}
    global_stats = {"starts": 0, "wins": 0, "podiums": 0, "top10": 0}
    for index, key in enumerate(race_keys):
        current = races[key]
        history = [{**r, "rank_target": max(1, 21 - int(r["finish_position"]))}
                   for prior in race_keys[:index] for r in races[prior]]
        if not current:
            continue
        model = fit_ranker(history, feature_names=feature_names)
        model_preds = predict_race(current, model, fallback="grid", feature_names=feature_names)
        race_output = {"season": key[0], "round": key[1], "model": model_preds,
                       "model_fitted": model is not None}
        for kind in ("grid", "championship"):
            race_output[kind] = predict_race(current, scores=baseline_scores(current, kind))
        race_output["grid_slot"] = grid_slot_predictions(current, slot_stats, global_stats)
        race_output["actual"] = [{"driver_id": r["driver_id"], "finish_position": r["finish_position"]} for r in current]
        all_predictions.append(race_output)
        actual = {r["driver_id"]: int(r["finish_position"]) for r in current}
        for row in current:
            finish = actual.get(row["driver_id"])
            if finish is None:
                continue
            slot = int(row.get("grid_position") or 20)
            stats = slot_stats.setdefault(slot, {"starts": 0, "wins": 0, "podiums": 0, "top10": 0, "finish_sum": 0})
            stats["starts"] += 1
            stats["wins"] += int(finish == 1)
            stats["podiums"] += int(finish <= 3)
            stats["top10"] += int(finish <= 10)
            stats["finish_sum"] += finish
            global_stats["starts"] += 1
            global_stats["wins"] += int(finish == 1)
            global_stats["podiums"] += int(finish <= 3)
            global_stats["top10"] += int(finish <= 10)
    for label in ("model", "grid", "championship", "grid_slot"):
        summaries[label] = _metrics(all_predictions, label)
    model_corr = summaries["model"]["spearman_rank_correlation"]
    grid_corr = summaries["grid"]["spearman_rank_correlation"]
    return {"metrics": summaries, "predictions": all_predictions,
            "warmup_grid_races": sum(not race["model_fitted"] for race in all_predictions),
            "beats_grid": model_corr is not None and grid_corr is not None and model_corr > grid_corr}


def evaluate_feature_sets(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Test each candidate alone against the existing feature set, then retain only robust gains."""
    base = walk_forward(rows, BASE_FEATURES)
    trials = {"base": base}
    for feature in EXPERIMENT_FEATURES:
        trials[feature] = walk_forward(rows, [*BASE_FEATURES, feature])
    selected = list(BASE_FEATURES)
    base_metrics = base["metrics"]["model"]
    changes = []
    for feature in EXPERIMENT_FEATURES:
        candidate = trials[feature]
        new = candidate["metrics"]["model"]
        keep = (new["winner_log_loss"] < base_metrics["winner_log_loss"]
                and new["top3_hit_rate"] >= base_metrics["top3_hit_rate"]
                and new["winner_brier_score"] <= base_metrics["winner_brier_score"])
        changes.append({"feature": feature, "selected": keep,
                        "spearman_rank_correlation": new["spearman_rank_correlation"],
                        "top3_hit_rate": new["top3_hit_rate"],
                        "winner_log_loss": new["winner_log_loss"],
                        "winner_brier_score": new["winner_brier_score"],
                        "delta_winner_log_loss": new["winner_log_loss"] - base["metrics"]["model"]["winner_log_loss"],
                        "delta_winner_brier_score": new["winner_brier_score"] - base["metrics"]["model"]["winner_brier_score"],
                        "delta_top3_hit_rate": new["top3_hit_rate"] - base["metrics"]["model"]["top3_hit_rate"]})
        if keep:
            selected.append(feature)
            chosen = candidate
    chosen = walk_forward(rows, selected)
    combined_metrics = chosen["metrics"]["model"]
    base_metrics = base["metrics"]["model"]
    combined_kept = (combined_metrics["winner_log_loss"] < base_metrics["winner_log_loss"]
                     and combined_metrics["top3_hit_rate"] >= base_metrics["top3_hit_rate"]
                     and combined_metrics["winner_brier_score"] <= base_metrics["winner_brier_score"])
    if not combined_kept:
        selected = list(BASE_FEATURES)
        chosen = base
        for item in changes:
            item["selected"] = False
    return {"metrics": chosen["metrics"], "predictions": chosen["predictions"],
            "warmup_grid_races": chosen["warmup_grid_races"], "beats_grid": chosen["beats_grid"],
            "selected_features": selected, "feature_experiments": changes,
            "feature_set_metrics": {**{name: result["metrics"] for name, result in trials.items()},
                                    "selected_combined": chosen["metrics"]},
            "combined_feature_set_kept": combined_kept}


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
