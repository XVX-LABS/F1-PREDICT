const API_BASE = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '');

export type DriverPrediction = {
  driver_id: string;
  expected_position: number;
  win_probability: number;
  podium_probability: number;
  top10_probability: number;
};

export type RacePrediction = {
  season: number;
  round: number;
  predictions: DriverPrediction[];
};

export type RaceBacktestPrediction = {
  season: number;
  round: number;
  model_fitted?: boolean;
  model: DriverPrediction[];
  grid: DriverPrediction[];
  grid_slot: DriverPrediction[];
  championship: DriverPrediction[];
  actual: Array<{ driver_id: string; finish_position: number }>;
};

export type MetricSummary = {
  races: number;
  spearman_rank_correlation: number | null;
  top3_hit_rate: number | null;
  winner_log_loss: number | null;
  winner_brier_score: number | null;
  calibration_curve: Array<{
    bin: number;
    count: number;
    mean_predicted: number;
    observed_rate: number;
  }>;
};

export type BacktestReport = {
  generated_at?: string;
  evaluated_races: number;
  warmup_grid_races?: number;
  qualifying_gap_coverage?: number;
  metrics: { model: MetricSummary; grid: MetricSummary; championship: MetricSummary; grid_slot: MetricSummary };
  beats_grid: boolean;
  conclusion: string;
  selected_features?: string[];
  feature_experiments?: Array<{
    feature: string;
    selected: boolean;
    spearman_rank_correlation: number;
    top3_hit_rate: number;
    winner_log_loss: number;
    winner_brier_score: number;
    delta_winner_log_loss: number;
    delta_winner_brier_score: number;
    delta_top3_hit_rate: number;
  }>;
  qualifying_gap_source_coverage?: Record<string, number>;
  feature_coverage?: Record<string, number>;
  combined_feature_set_kept?: boolean;
  core_feature_metrics?: MetricSummary;
  selected_feature_metrics?: MetricSummary;
  predictions: RaceBacktestPrediction[];
};

export type DriverRecord = {
  id: string;
  name: string;
  number?: number | null;
  country_code?: string | null;
  constructor_id?: string | null;
  constructors?: { name?: string; color?: string | null } | null;
};

export type RaceRecord = {
  season: number;
  round: number;
  name?: string;
  circuit?: string;
  race_date?: string;
};

export type ReplayAvailability = {
  available: string[];
  drivers: Record<string, number>;
};

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, { signal, headers: { Accept: 'application/json' } });
  if (!response.ok) {
    const message = await response.text().catch(() => '');
    throw new Error(message || `The server returned ${response.status}.`);
  }
  return response.json() as Promise<T>;
}

export function explainRequestError(error: Error): string {
  return error.name === 'TypeError' || error.message === 'Failed to fetch'
    ? 'The backend did not respond.'
    : error.message;
}

export const api = {
  nextPrediction: (signal?: AbortSignal) => getJson<RacePrediction>('/api/predictions/next', signal),
  racePrediction: (season: number, round: number, signal?: AbortSignal) => getJson<RacePrediction>(`/api/predictions/${season}/${round}`, signal),
  backtest: (signal?: AbortSignal) => getJson<BacktestReport>('/api/predictions/backtest', signal),
  drivers: (signal?: AbortSignal) => getJson<DriverRecord[]>('/api/drivers/', signal),
  races: (season: number, signal?: AbortSignal) => getJson<RaceRecord[]>(`/api/races/?season=${season}`, signal),
  replayAvailability: (signal?: AbortSignal) => getJson<ReplayAvailability>('/api/races/replay/available', signal),
};

export function driverLabel(id: string, drivers: DriverRecord[] = []): string {
  return drivers.find((driver) => driver.id.toLowerCase() === id.toLowerCase())?.name || id;
}
