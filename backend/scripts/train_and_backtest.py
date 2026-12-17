"""Fetch raw data, run walk-forward evaluation and persist prediction artifacts."""
from __future__ import annotations

import json
import pickle
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from prediction.data import load_seasons
from prediction.evaluation import evaluate_feature_sets
from prediction.features import build_feature_rows
from prediction.model import fit_ranker

ARTIFACTS = BACKEND / "prediction_artifacts"


def main():
    rows = build_feature_rows(load_seasons())
    if not rows:
        raise SystemExit("No completed race data available; check Jolpica connectivity and raw cache.")
    backtest = evaluate_feature_sets(rows)
    train_rows = [{**r, "rank_target": max(1, 21 - int(r["finish_position"]))} for r in rows]
    model = fit_ranker(train_rows, feature_names=backtest["selected_features"])
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS / "backtest_predictions.json").write_text(json.dumps(backtest["predictions"], indent=2), encoding="utf-8")
    conclusion = ("The ranking model beats the grid baseline on Spearman correlation."
                  if backtest["beats_grid"] else
                  "The ranking model does not beat the grid baseline on Spearman correlation.")
    source_counts = {"jolpica_dump": 0, "fastf1": 0, "missing": 0}
    for row in rows:
        source = row.get("qualifying_gap_source")
        source_counts[source if source in ("jolpica_dump", "fastf1") else "missing"] += 1
    report = {"generated_at": datetime.now(timezone.utc).isoformat(),
              "evaluated_races": len(backtest["predictions"]), "metrics": backtest["metrics"],
              "warmup_grid_races": backtest["warmup_grid_races"],
              "qualifying_gap_coverage": (sum(r["qualifying_gap"] is not None for r in rows) / len(rows)),
              "qualifying_gap_source_coverage": {key: value / len(rows) for key, value in source_counts.items()},
              "beats_grid": backtest["beats_grid"], "conclusion": conclusion,
              "selected_features": backtest["selected_features"],
              "feature_experiments": backtest["feature_experiments"],
              "feature_set_metrics": backtest["feature_set_metrics"],
              "core_feature_metrics": backtest["feature_set_metrics"]["base"]["model"],
              "selected_feature_metrics": backtest["metrics"]["model"],
              "feature_coverage": {feature: sum(row.get(feature) is not None for row in rows) / len(rows)
                                   for feature in ("dnf_rate", "constructor_dnf_rate", "grid_finish_delta_circuit",
                                                   "constructor_pace_delta", "wet_form")},
              "combined_feature_set_kept": backtest["combined_feature_set_kept"]}
    (ARTIFACTS / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if model is not None:
        with (ARTIFACTS / "ranker.pkl").open("wb") as handle:
            pickle.dump(model, handle)
        (ARTIFACTS / "ranker_fallback.json").unlink(missing_ok=True)
    else:
        # Marker artifact documents that inference currently uses the grid fallback.
        (ARTIFACTS / "ranker_fallback.json").write_text(json.dumps({"model": None, "fallback": "grid", "reason": "insufficient training data or LightGBM unavailable"}, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
