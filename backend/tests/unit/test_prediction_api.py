import json

from fastapi.testclient import TestClient
from fastapi import FastAPI

from api import predictions
from prediction import data as prediction_data


def _client():
    app = FastAPI()
    app.include_router(predictions.router)
    return TestClient(app)


def test_prediction_endpoints_return_pydantic_shapes(tmp_path, monkeypatch):
    monkeypatch.setattr(predictions, "ARTIFACTS", tmp_path)
    race = {"season": 2024, "round": 1, "date": "2099-03-01", "circuit": "test", "results": [],
            "qualifying": [{"driver": {"driverId": "d1"}, "position": "1", "Q1": "1:30.000"}]}
    monkeypatch.setattr(predictions, "load_seasons", lambda refresh_current=False, include_qualifying_timing=True: [{"season": 2024, "races": [race]}])
    monkeypatch.setattr(predictions, "fit_ranker", lambda rows, feature_names=None: None)
    monkeypatch.setattr(prediction_data, "_add_fastf1_qualifying_gaps", lambda seasons: None)
    (tmp_path / "backtest_predictions.json").write_text("[]")
    (tmp_path / "metrics.json").write_text(json.dumps({"metrics": {}, "beats_grid": False,
                                                       "conclusion": "The model does not beat grid.",
                                                       "warmup_grid_races": 1, "qualifying_gap_coverage": 0.25}))
    client = _client()
    assert client.get("/api/predictions/next").status_code == 200
    assert client.get("/api/predictions/2024/1").json()["predictions"][0]["driver_id"] == "d1"
    assert client.get("/api/predictions/backtest").status_code == 200
    assert client.get("/api/predictions/backtest").json()["qualifying_gap_coverage"] == 0.25


def test_prediction_endpoint_reports_missing_race(monkeypatch):
    monkeypatch.setattr(predictions, "load_seasons", lambda refresh_current=False, include_qualifying_timing=True: [])
    client = _client()
    response = client.get("/api/predictions/1900/99")
    assert response.status_code == 404


def test_specific_completed_race_uses_walk_forward_artifact(tmp_path, monkeypatch):
    monkeypatch.setattr(predictions, "ARTIFACTS", tmp_path)
    race = {"season": 2024, "round": 5, "model": [{"driver_id": "d1", "expected_position": 2,
            "win_probability": 0.2, "podium_probability": 0.6, "top10_probability": 0.9}]}
    (tmp_path / "backtest_predictions.json").write_text(json.dumps([race]))
    response = _client().get("/api/predictions/2024/5")
    assert response.status_code == 200
    assert response.json()["predictions"][0]["expected_position"] == 2
