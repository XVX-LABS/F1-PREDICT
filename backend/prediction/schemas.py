from pydantic import BaseModel, Field


class DriverPrediction(BaseModel):
    driver_id: str
    expected_position: float = Field(ge=1)
    win_probability: float = Field(ge=0, le=1)
    podium_probability: float = Field(ge=0, le=1)
    top10_probability: float = Field(ge=0, le=1)


class RacePredictionResponse(BaseModel):
    season: int
    round: int
    predictions: list[DriverPrediction]


class BacktestResponse(BaseModel):
    metrics: dict[str, dict]
    beats_grid: bool
    conclusion: str
    predictions: list[dict]
    generated_at: str | None = None
    evaluated_races: int = 0
    warmup_grid_races: int = 0
    qualifying_gap_coverage: float = Field(ge=0, le=1, default=0.0)
