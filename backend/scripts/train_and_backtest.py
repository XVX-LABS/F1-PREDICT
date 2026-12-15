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
from prediction.evaluation import walk_forward
from prediction.features import build_feature_rows
from prediction.model import fit_ranker

ARTIFACTS = BACKEND / "prediction_artifacts"


def main():
    rows = build_feature_rows(load_seasons())
    if not rows:
        raise SystemExit("No completed race data available; check Jolpica connectivity and raw cache.")
    backtest = walk_forward(rows)
    train_rows = [{**r, "rank_target": max(1, 21 - int(r["finish_position"]))} for r in rows]
    model = fit_ranker(train_rows)
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS / "backtest_predictions.json").write_text(json.dumps(backtest["predictions"], indent=2), encoding="utf-8")
    conclusion = ("The ranking model beats the grid baseline on Spearman correlation."
                  if backtest["beats_grid"] else
                  "The ranking model does not beat the grid baseline on Spearman correlation.")
    report = {"generated_at": datetime.now(timezone.utc).isoformat(),
              "evaluated_races": len(backtest["predictions"]), "metrics": backtest["metrics"],
              "warmup_grid_races": backtest["warmup_grid_races"],
              "qualifying_gap_coverage": (sum(r["qualifying_gap"] is not None for r in rows) / len(rows)),
              "beats_grid": backtest["beats_grid"], "conclusion": conclusion}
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
