import { RaceBacktestPrediction } from '../api/client';

export type RaceScore = {
  modelTop3: number;
  gridTop3: number;
  championshipTop3: number;
  gridSlotTop3: number;
  modelSpearman: number | null;
  gridSpearman: number | null;
  championshipSpearman: number | null;
  gridSlotSpearman: number | null;
};

export function scoreRace(race: RaceBacktestPrediction): RaceScore {
  const actualTop = new Set(race.actual.filter((row) => row.finish_position <= 3).map((row) => row.driver_id));
  const hitCount = (method: 'model' | 'grid' | 'championship' | 'grid_slot') =>
    race[method].slice().sort((a, b) => a.expected_position - b.expected_position).slice(0, 3)
      .filter((row) => actualTop.has(row.driver_id)).length;
  return {
    modelTop3: hitCount('model'),
    gridTop3: hitCount('grid'),
    championshipTop3: hitCount('championship'),
    gridSlotTop3: hitCount('grid_slot'),
    modelSpearman: spearman(race, 'model'),
    gridSpearman: spearman(race, 'grid'),
    championshipSpearman: spearman(race, 'championship'),
    gridSlotSpearman: spearman(race, 'grid_slot'),
  };
}

function spearman(race: RaceBacktestPrediction, method: 'model' | 'grid' | 'championship' | 'grid_slot'): number | null {
  const actual = new Map(race.actual.map((row) => [row.driver_id, row.finish_position]));
  const rows = race[method].filter((row) => actual.has(row.driver_id));
  if (rows.length < 3) return null;
  const actualRank = new Map([...rows].sort((a, b) => actual.get(a.driver_id)! - actual.get(b.driver_id)!)
    .map((row, index) => [row.driver_id, index + 1]));
  const predictedRank = new Map([...rows].sort((a, b) => a.expected_position - b.expected_position)
    .map((row, index) => [row.driver_id, index + 1]));
  const actualValues = rows.map((row) => actualRank.get(row.driver_id)!);
  const predictedValues = rows.map((row) => predictedRank.get(row.driver_id)!);
  return correlation(actualValues, predictedValues);
}

function correlation(left: number[], right: number[]): number | null {
  const meanLeft = left.reduce((sum, value) => sum + value, 0) / left.length;
  const meanRight = right.reduce((sum, value) => sum + value, 0) / right.length;
  const numerator = left.reduce((sum, value, index) => sum + (value - meanLeft) * (right[index] - meanRight), 0);
  const leftSq = left.reduce((sum, value) => sum + (value - meanLeft) ** 2, 0);
  const rightSq = right.reduce((sum, value) => sum + (value - meanRight) ** 2, 0);
  const denominator = Math.sqrt(leftSq * rightSq);
  return denominator ? numerator / denominator : null;
}

export function percent(value: number | null | undefined): string {
  return value == null ? '—' : `${(value * 100).toFixed(1)}%`;
}

export function decimal(value: number | null | undefined, places = 3): string {
  return value == null ? '—' : value.toFixed(places);
}
