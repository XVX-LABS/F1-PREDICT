from prediction.features import build_feature_rows
from prediction import evaluation
from prediction.model import FEATURES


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
    first = next(row for row in build_feature_rows([{"season": 2024, "races": baseline}]) if row["round"] == 2)
    second = next(row for row in build_feature_rows([{"season": 2024, "races": changed}]) if row["round"] == 2)
    feature_names = ("grid_position", "qualifying_gap", "driver_form", "constructor_form", "circuit_form", "dnf_rate", "championship_points")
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
    assert fit_keys == [set(), {(2024, 1)}, {(2024, 1), (2024, 2)}, {(2024, 1), (2024, 2), (2024, 3)}]
    for race, fitted in zip(results["predictions"], fit_keys):
        assert (race["season"], race["round"]) not in fitted
