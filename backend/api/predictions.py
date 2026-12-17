import json
import pickle
from pathlib import Path

from fastapi import APIRouter, HTTPException

from prediction.data import load_qualifying, load_seasons
from prediction.features import build_feature_rows
from prediction.model import fit_ranker, predict_race
from prediction.schemas import BacktestResponse, RacePredictionResponse

router = APIRouter(prefix="/api/predictions", tags=["predictions"])
ARTIFACTS = Path(__file__).resolve().parents[1] / "prediction_artifacts"


def _data():
    path = ARTIFACTS / "backtest_predictions.json"
    if not path.exists():
        raise HTTPException(status_code=503, detail="Prediction artifacts are unavailable; run train_and_backtest.py")
    return json.loads(path.read_text(encoding="utf-8"))


@router.get("/backtest", response_model=BacktestResponse)
def backtest():
    metrics_path = ARTIFACTS / "metrics.json"
    if not metrics_path.exists():
        raise HTTPException(status_code=503, detail="Prediction metrics are unavailable")
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    return {**metrics, "predictions": _data()}


@router.get("/next", response_model=RacePredictionResponse)
def next_prediction():
    return _forecast(None, None)


@router.get("/{season}/{round_num}", response_model=RacePredictionResponse)
def race_prediction(season: int, round_num: int):
    for race in _data_if_available():
        if race["season"] == season and race["round"] == round_num:
            return {"season": season, "round": round_num, "predictions": race["model"]}
    return _forecast(season, round_num)


def _data_if_available():
    path = ARTIFACTS / "backtest_predictions.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def _forecast(requested_season, requested_round):
    seasons = load_seasons(refresh_current=True, include_qualifying_timing=False)
    races = sorted((race for season in seasons for race in season["races"]), key=lambda r: (r["date"], r["season"], r["round"]))
    target = next((race for race in races if (requested_season is None or race["season"] == requested_season)
                   and (requested_round is None or race["round"] == requested_round) and not race["results"]), None)
    if target is None:
        raise HTTPException(status_code=404, detail="No scheduled race without results was found")
    if not target["qualifying"]:
        target["qualifying"] = load_qualifying(target["season"], target["round"], refresh=True)
    # Only the requested event needs live FastF1 qualifying lap enrichment.
    from prediction.data import _add_fastf1_qualifying_gaps
    _add_fastf1_qualifying_gaps([{"season": target["season"], "races": [target]}])
    prior_seasons = [{"season": season["season"], "races": [race for race in season["races"]
                      if (race["date"], race["season"], race["round"]) < (target["date"], target["season"], target["round"]) and race["results"]]}
                     for season in seasons]
    prior_rows = build_feature_rows(prior_seasons)
    through_target = [{"season": season["season"], "races": [race for race in season["races"]
                      if (race["date"], race["season"], race["round"]) < (target["date"], target["season"], target["round"]) and race["results"]] +
                      ([target] if season["season"] == target["season"] else [])} for season in seasons]
    through_rows = build_feature_rows(through_target)
    target_rows = [row for row in through_rows if row["season"] == target["season"] and row["round"] == target["round"]]
    if not target_rows:
        raise HTTPException(status_code=503, detail="Qualifying data for this race is not available")
    model_path = ARTIFACTS / "ranker.pkl"
    model = None
    if model_path.exists():
        with model_path.open("rb") as handle:
            model = pickle.load(handle)
    metrics_path = ARTIFACTS / "metrics.json"
    selected_features = json.loads(metrics_path.read_text(encoding="utf-8")).get("selected_features") if metrics_path.exists() else None
    if model is None:
        train = [{**row, "rank_target": max(1, 21 - int(row["finish_position"]))} for row in prior_rows]
        model = fit_ranker(train, feature_names=selected_features)
    return {"season": target["season"], "round": target["round"],
            "predictions": predict_race(target_rows, model, feature_names=selected_features)}
