import json
from datetime import date

from prediction.features import build_feature_rows
from prediction import evaluation
from prediction.model import FEATURES
from prediction import data


def _race(round_num, position):
    return {"season": 2024, "round": round_num, "date": f"2024-03-{round_num:02d}", "circuit": "test",
            "qualifying": [{"driver": {"driverId": "d1"}, "position": "1", "Q1": "1:30.000"}],
            "results": [{"driver": {"driverId": "d1"}, "constructor": {"constructorId": "c1"},
                         "position": str(position), "status": "Finished"}]}


def test_features_only_use_races_strictly_before_prediction():
    before = build_feature_rows([{"season": 2024, "races": [_race(1, 1), _race(2, 2)]}])
    after = build_feature_rows([{"season": 2024, "races": [_race(1, 1), _race(2, 2), _race(3, 20)]}])
    target_before = next(row for row in before if row["round"] == 2)
    target_after = next(row for row in after if row["round"] == 2)
    assert {k: target_before[k] for k in ("driver_form", "constructor_form", "circuit_form", "dnf_rate")} == {
        k: target_after[k] for k in ("driver_form", "constructor_form", "circuit_form", "dnf_rate")}
    assert target_before["driver_form"] == 1
    assert target_before["circuit_form"] == 1
    assert FEATURES == ["grid_position", "qualifying_gap", "driver_form", "constructor_form", "circuit_form", "dnf_rate"]


def test_changing_target_and_later_outcomes_does_not_change_target_features():
    baseline = [_race(1, 1), _race(2, 2), _race(3, 3)]
    changed = [_race(1, 1), _race(2, 19), _race(3, 1)]
    changed[1]["results"][0]["constructor"]["constructorId"] = "post-race-only-change"
    first = next(row for row in build_feature_rows([{"season": 2024, "races": baseline}]) if row["round"] == 2)
    second = next(row for row in build_feature_rows([{"season": 2024, "races": changed}]) if row["round"] == 2)
    feature_names = ("grid_position", "qualifying_gap", "driver_form", "constructor_form", "circuit_form", "dnf_rate", "championship_points", "constructor_id")
    assert {key: first[key] for key in feature_names} == {key: second[key] for key in feature_names}


def test_walk_forward_training_contains_only_earlier_races(monkeypatch):
    rows = []
    for round_num in range(1, 5):
        race = _race(round_num, round_num)
        race["qualifying"].append({"driver": {"driverId": "d2"}, "position": "2", "Q1": "1:31.000"})
        race["results"].append({"driver": {"driverId": "d2"}, "constructor": {"constructorId": "c2"},
                                "position": str(21 - round_num), "status": "Finished"})
        rows.extend(build_feature_rows([{"season": 2024, "races": [race]}]))
    # Feature generation above is isolated per event; evaluation split invariant is tested via labels.
    fit_keys = []

    class FakeRanker:
        def predict(self, matrix):
            return [0.0] * len(matrix)

    def capture_fit(train_rows):
        fit_keys.append({(r["season"], r["round"]) for r in train_rows})
        return FakeRanker() if train_rows else None

    monkeypatch.setattr(evaluation, "fit_ranker", capture_fit)
    # Use rows with chronological race keys; every holdout should be absent from that fit.
    results = evaluation.walk_forward(rows)
    assert len(results["predictions"]) == 4
    assert results["warmup_grid_races"] == 1
    assert results["predictions"][0]["model_fitted"] is False
    assert results["predictions"][1]["model_fitted"] is True
    assert fit_keys == [set(), {(2024, 1)}, {(2024, 1), (2024, 2)}, {(2024, 1), (2024, 2), (2024, 3)}]
    for race, fitted in zip(results["predictions"], fit_keys):
        assert (race["season"], race["round"]) not in fitted


def test_jolpica_dump_relations_build_real_race_and_qualifying_rows(monkeypatch):
    tables = {
        "formula_one_season": [{"id": "s1", "year": "2024"}],
        "formula_one_circuit": [{"id": "c1", "reference": "test", "name": "Test Circuit"}],
        "formula_one_round": [{"id": "r1", "season_id": "s1", "circuit_id": "c1", "number": "1", "date": "2024-03-01"}],
        "formula_one_session": [
            {"id": "race1", "round_id": "r1", "type": "R"},
            {"id": "qual1", "round_id": "r1", "type": "Q1"},
        ],
        "formula_one_sessionentry": [
            {"id": "1", "session_id": "race1", "round_entry_id": "entry1", "position": "1", "detail": "Finished", "grid": "1"},
            {"id": "2", "session_id": "qual1", "round_entry_id": "entry1", "position": "1", "detail": "", "grid": "1", "time": "1:30.000"},
        ],
        "formula_one_roundentry": [{"id": "entry1", "round_id": "r1", "team_driver_id": "td1", "car_number": "1"}],
        "formula_one_teamdriver": [{"id": "td1", "driver_id": "d1", "team_id": "t1"}],
        "formula_one_driver": [{"id": "d1", "reference": "driver-one", "forename": "Driver", "surname": "One"}],
        "formula_one_team": [{"id": "t1", "reference": "team-one", "name": "Team One"}],
    }
    monkeypatch.setattr(data, "_read_dump", lambda: tables)

    seasons = data._dump_seasons(2018, 2024)
    event = seasons[2024][1]
    assert event["circuit"] == "test"
    assert event["results"][0]["driver"]["driverId"] == "driver-one"
    assert event["results"][0]["constructor"]["constructorId"] == "team-one"
    assert event["qualifying"][0]["Q1"] == "1:30.000"


def test_fastf1_lap_timing_enrichment_uses_driver_codes_and_keeps_missing_values(monkeypatch):
    seasons = [{"season": 2024, "races": [{"round": 1, "qualifying": [
        {"driver": {"driverId": "driver-one", "code": "AAA"}, "Q1": "", "Q2": "", "Q3": ""},
        {"driver": {"driverId": "driver-two", "code": "BBB"}, "Q1": "", "Q2": "", "Q3": ""},
        {"driver": {"driverId": "driver-three", "code": "CCC"}, "Q1": "", "Q2": "", "Q3": ""},
    ]}]}]
    monkeypatch.setattr(data, "_fastf1_qualifying_timing", lambda year, round_num: {
        "aaa": {"best_seconds": 90.0}, "bbb": {"best_seconds": 91.5}})

    data._add_fastf1_qualifying_gaps(seasons)
    assert [row["Q3"] for row in seasons[0]["races"][0]["qualifying"]] == [90.0, 91.5, ""]


def test_season_loader_excludes_scheduled_events_without_results(monkeypatch):
    completed = {"season": 2024, "round": 1, "date": "2024-03-01", "results": [{"position": "1"}], "qualifying": []}
    incomplete = {"season": 2024, "round": 2, "date": "2024-04-01", "results": [], "qualifying": []}
    monkeypatch.setattr(data, "_dump_seasons", lambda start, end: {2024: {1: completed, 2: incomplete}})
    monkeypatch.setattr(data, "_raw_api", lambda key, fetch, refresh=False: ([
        {"round": "1", "date": "2024-03-01"}, {"round": "2", "date": "2024-04-01"}
    ] if key == "schedule:2024" else []))

    seasons = data.load_seasons(today=date(2024, 5, 1), include_qualifying_timing=False)
    assert [race["round"] for race in seasons[0]["races"]] == [1]


def test_raw_jolpica_response_body_is_cached_not_only_parsed_collection(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(data.jolpica_client, "last_raw_response", {"MRData": {"RaceTable": {"Races": []}}})

    parsed = data._raw_api("schedule:2099", lambda: [{"round": "1"}])
    cached_file = next(tmp_path.glob("*.json"))
    raw = json.loads(cached_file.read_text(encoding="utf-8"))
    assert parsed == [{"round": "1"}]
    assert "MRData" in raw
