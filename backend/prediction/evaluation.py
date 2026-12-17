"""Race-wise walk-forward scoring, feature selection, and paired uncertainty."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

import numpy as np
from scipy.stats import spearmanr

from prediction.model import BASE_FEATURES, EXPERIMENT_FEATURES, grid_slot_predictions, fit_ranker, rank_predictions, predict_race

METRICS = ("spearman_rank_correlation", "top3_hit_rate", "winner_log_loss", "winner_brier_score")


def walk_forward(rows: list[dict[str, Any]], feature_names: list[str] | None = None,
                 evaluation_start_year: int | None = None) -> dict[str, Any]:
    """For each holdout, fit only on earlier races; optionally return a later-period test."""
    feature_names = feature_names or BASE_FEATURES
    races: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        races[(int(row["season"]), int(row["round"]))].append(row)
    race_keys = sorted(races)
    predictions = []
    slot_stats: dict[int, dict[str, float]] = {}
    global_stats = {"starts": 0, "wins": 0, "podiums": 0, "top10": 0}
    for index, key in enumerate(race_keys):
        current = races[key]
        history = [{**row, "rank_target": max(1, 21 - int(row["finish_position"]))}
                   for prior in race_keys[:index] for row in races[prior]]
        include = evaluation_start_year is None or key[0] >= evaluation_start_year
        if include:
            model = fit_ranker(history, feature_names=feature_names)
            model_preds = predict_race(current, model, fallback="grid", feature_names=feature_names)
            race_output = {"season": key[0], "round": key[1], "model": model_preds,
                           "model_fitted": model is not None}
            race_output["grid"] = rank_predictions(current, "grid")
            race_output["championship"] = rank_predictions(current, "championship")
            race_output["grid_slot"] = grid_slot_predictions(current, slot_stats, global_stats)
            race_output["actual"] = [{"driver_id": row["driver_id"], "finish_position": int(row["finish_position"]),
                                      "has_qualifying_gap": row.get("qualifying_gap") is not None}
                                     for row in current]
            predictions.append(race_output)

        # Update probability-baseline statistics only after the holdout was scored.
        actual = {row["driver_id"]: int(row["finish_position"]) for row in current}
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
    summaries = {label: _metrics(predictions, label) for label in ("model", "grid", "championship", "grid_slot")}
    model_corr = summaries["model"]["spearman_rank_correlation"]
    grid_corr = summaries["grid"]["spearman_rank_correlation"]
    return {"metrics": summaries, "predictions": predictions,
            "warmup_grid_races": sum(not race["model_fitted"] for race in predictions),
            "beats_grid": model_corr is not None and grid_corr is not None and model_corr > grid_corr}


def evaluate_feature_sets(rows: list[dict[str, Any]], selection_end_year: int = 2023) -> dict[str, Any]:
    """Select features only on walk-forward results ending no later than selection_end_year."""
    selection_rows = [row for row in rows if int(row["season"]) <= selection_end_year]
    if not selection_rows:
        raise ValueError(f"No rows available through feature selection year {selection_end_year}.")
    base = walk_forward(selection_rows, BASE_FEATURES)
    trials = {"base": base}
    for feature in EXPERIMENT_FEATURES:
        trials[feature] = walk_forward(selection_rows, [*BASE_FEATURES, feature])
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
                        **{metric: new[metric] for metric in METRICS},
                        "delta_winner_log_loss": new["winner_log_loss"] - base_metrics["winner_log_loss"],
                        "delta_winner_brier_score": new["winner_brier_score"] - base_metrics["winner_brier_score"],
                        "delta_top3_hit_rate": new["top3_hit_rate"] - base_metrics["top3_hit_rate"]})
        if keep:
            selected.append(feature)
    selected_eval = walk_forward(selection_rows, selected)
    selected_metrics = selected_eval["metrics"]["model"]
    combined_kept = (selected_metrics["winner_log_loss"] < base_metrics["winner_log_loss"]
                     and selected_metrics["top3_hit_rate"] >= base_metrics["top3_hit_rate"]
                     and selected_metrics["winner_brier_score"] <= base_metrics["winner_brier_score"])
    if not combined_kept:
        selected = list(BASE_FEATURES)
        selected_eval = base
        for item in changes:
            item["selected"] = False
    return {"selected_features": selected, "selection_start_year": min(int(row["season"]) for row in selection_rows),
            "selection_end_year": selection_end_year, "selection_races": len({(r["season"], r["round"]) for r in selection_rows}),
            "feature_experiments": changes, "feature_set_metrics": {**{name: trial["metrics"] for name, trial in trials.items()},
                                                                     "selected_combined": selected_eval["metrics"]},
            "core_feature_metrics": base_metrics, "selected_feature_metrics": selected_eval["metrics"]["model"],
            "combined_feature_set_kept": combined_kept}


def paired_bootstrap_intervals(predictions: list[dict[str, Any]], baselines=("grid", "championship", "grid_slot"),
                               repetitions: int = 10000, seed: int = 240517) -> dict[str, Any]:
    """Percentile 95% CIs for paired per-race model-minus-baseline metric deltas."""
    output = {}
    for baseline in baselines:
        paired = {metric: [] for metric in METRICS}
        for race in predictions:
            model_values = _race_metrics(race, "model")
            base_values = _race_metrics(race, baseline)
            for metric in METRICS:
                if model_values[metric] is not None and base_values[metric] is not None:
                    paired[metric].append(model_values[metric] - base_values[metric])
        output[f"model_vs_{baseline}"] = {}
        for metric, differences in paired.items():
            if not differences:
                output[f"model_vs_{baseline}"][metric] = None
                continue
            values = np.asarray(differences, dtype=float)
            rng = np.random.default_rng(seed)
            samples = rng.choice(values, size=(repetitions, len(values)), replace=True).mean(axis=1)
            output[f"model_vs_{baseline}"][metric] = {
                "estimate": float(values.mean()), "lower_95": float(np.quantile(samples, 0.025)),
                "upper_95": float(np.quantile(samples, 0.975)), "paired_races": len(values),
            }
    return output


def historical_reconciliation(predictions: list[dict[str, Any]]) -> dict[str, Any]:
    """Re-score the previous all-era artifact, marking order baselines probability-free."""
    cleaned = []
    for race in predictions:
        copied = dict(race)
        copied["grid"] = [{**row, "win_probability": None, "podium_probability": None, "top10_probability": None}
                          for row in race["grid"]]
        copied["championship"] = [{**row, "win_probability": None, "podium_probability": None, "top10_probability": None}
                                  for row in race["championship"]]
        cleaned.append(copied)
    return {label: _metrics(cleaned, label) for label in ("grid", "championship", "grid_slot", "model")}


def qualifying_gap_groups(predictions: list[dict[str, Any]]) -> dict[str, Any]:
    """Report complete-race cohorts and one-vs-rest driver-entry scores by gap availability."""
    race_groups = {"races_with_any_gap": [], "races_without_gaps": []}
    for race in predictions:
        covered = any(row.get("has_qualifying_gap") for row in race["actual"])
        race_groups["races_with_any_gap" if covered else "races_without_gaps"].append(race)
    race_summary = {name: {"races": len(group), "metrics": _metrics(group, "model")}
                    for name, group in race_groups.items()}
    driver_summary = {}
    for has_gap, name in ((True, "drivers_with_gaps"), (False, "drivers_without_gaps")):
        count = 0
        wins, win_brier, podium_brier, top10_brier, finish_abs_error = [], [], [], [], []
        for race in predictions:
            actual = {row["driver_id"]: row for row in race["actual"]}
            predicted = {row["driver_id"]: row for row in race["model"]}
            for driver_id, truth in actual.items():
                if bool(truth.get("has_qualifying_gap")) != has_gap or driver_id not in predicted:
                    continue
                row = predicted[driver_id]
                count += 1
                winner = float(truth["finish_position"] == 1)
                podium = float(truth["finish_position"] <= 3)
                top10 = float(truth["finish_position"] <= 10)
                pwin = _clip_probability(row["win_probability"])
                ppodium = _clip_probability(row["podium_probability"])
                ptop10 = _clip_probability(row["top10_probability"])
                wins.append(-(winner * np.log(pwin) + (1 - winner) * np.log(1 - pwin)))
                win_brier.append((pwin - winner) ** 2)
                podium_brier.append((ppodium - podium) ** 2)
                top10_brier.append((ptop10 - top10) ** 2)
                finish_abs_error.append(abs(float(row["expected_position"]) - float(truth["finish_position"])))
        driver_summary[name] = {"driver_race_entries": count,
                                "binary_win_log_loss": _avg(wins), "binary_win_brier": _avg(win_brier),
                                "podium_brier": _avg(podium_brier), "top10_brier": _avg(top10_brier),
                                "mean_absolute_finish_position_error": _avg(finish_abs_error)}
    return {"race_groups": race_summary, "driver_entry_groups": driver_summary}


def qualifying_gap_coverage_by_season(rows: list[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[int(row["season"])].append(row)
    return {str(year): {"driver_entries": len(group),
                        "entries_with_gaps": sum(row.get("qualifying_gap") is not None for row in group),
                        "coverage": sum(row.get("qualifying_gap") is not None for row in group) / len(group),
                        "races": len({row["round"] for row in group}),
                        "races_with_any_gap": len({row["round"] for row in group if row.get("qualifying_gap") is not None})}
            for year, group in sorted(grouped.items())}


def _metrics(predictions: list[dict[str, Any]], label: str) -> dict[str, Any]:
    per_race = [_race_metrics(race, label) for race in predictions]
    calibration = defaultdict(lambda: [0.0, 0.0, 0])
    for race in predictions:
        actual = {row["driver_id"]: int(row["finish_position"]) for row in race["actual"]}
        predicted = {row["driver_id"]: row for row in race[label]}
        for driver_id in actual.keys() & predicted.keys():
            probability = predicted[driver_id].get("win_probability")
            if probability is None:
                continue
            bucket = min(9, int(float(probability) * 10))
            calibration[bucket][0] += float(probability)
            calibration[bucket][1] += float(actual[driver_id] == 1)
            calibration[bucket][2] += 1
    return {"races": len(per_race), **{metric: _avg([row[metric] for row in per_race if row[metric] is not None]) for metric in METRICS},
            "calibration_curve": [{"bin": key, "count": value[2], "mean_predicted": value[0] / value[2],
                                   "observed_rate": value[1] / value[2]} for key, value in sorted(calibration.items())]}


def _race_metrics(race: dict[str, Any], label: str) -> dict[str, float | None]:
    actual = {row["driver_id"]: int(row["finish_position"]) for row in race["actual"]}
    predicted = {row["driver_id"]: row for row in race[label]}
    ids = [driver_id for driver_id in actual if driver_id in predicted]
    result: dict[str, float | None] = dict.fromkeys(METRICS, None)
    if len(ids) < 3:
        return result
    corr = float(spearmanr([actual[d] for d in ids], [predicted[d]["expected_position"] for d in ids]).statistic)
    result["spearman_rank_correlation"] = corr if np.isfinite(corr) else None
    expected_top = sorted(ids, key=lambda d: predicted[d]["expected_position"])[:3]
    actual_top = sorted(ids, key=lambda d: actual[d])[:3]
    result["top3_hit_rate"] = len(set(expected_top) & set(actual_top)) / 3
    probs = [predicted[d].get("win_probability") for d in ids]
    if all(prob is not None for prob in probs):
        probabilities = np.asarray(probs, dtype=float)
        winner = next((d for d in ids if actual[d] == 1), None)
        if winner is not None:
            p = _clip_probability(probabilities[ids.index(winner)])
            result["winner_log_loss"] = float(-np.log(p))
            truth = np.asarray([float(actual[d] == 1) for d in ids])
            result["winner_brier_score"] = float(np.sum((probabilities - truth) ** 2))
    return result


def _clip_probability(value: float) -> float:
    return max(1e-9, min(1.0 - 1e-9, float(value)))


def _avg(values):
    return float(np.mean(values)) if values else None
