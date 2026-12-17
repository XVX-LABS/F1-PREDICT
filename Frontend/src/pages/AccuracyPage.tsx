import { useQuery } from '@tanstack/react-query';
import { api, explainRequestError, MetricSummary } from '../api/client';
import RequestState from '../components/RequestState';
import { decimal, percent, scoreRace } from '../utils/backtest';

function CalibrationChart({ metrics }: { metrics: Record<string, MetricSummary> }) {
  const series = [
    { id: 'model', label: 'Model', color: 'var(--red)' },
    { id: 'grid', label: 'Grid order', color: 'var(--muted)' },
    { id: 'championship', label: 'Championship', color: 'var(--text)' },
    { id: 'grid_slot', label: 'Grid-slot history', color: 'var(--line)' },
  ] as const;
  const x = (value: number) => 44 + value * 260;
  const y = (value: number) => 214 - value * 180;
  return (
    <div className="calibration-layout">
      <div className="calibration-chart-wrap">
        <svg className="calibration-chart" viewBox="0 0 330 250" role="img" aria-labelledby="calibration-title calibration-description">
          <title id="calibration-title">Winner probability calibration</title>
          <desc id="calibration-description">Predicted winner probability compared with observed winner frequency for the model and baselines.</desc>
          {[0, 0.25, 0.5, 0.75, 1].map((tick) => <g key={tick}>
            <line x1={x(tick)} x2={x(tick)} y1="34" y2="214" stroke="var(--line)" />
            <line x1="44" x2="304" y1={y(tick)} y2={y(tick)} stroke="var(--line)" />
            <text x={x(tick)} y="235" textAnchor="middle" className="chart-label">{tick.toFixed(2)}</text>
            <text x="34" y={y(tick) + 4} textAnchor="end" className="chart-label">{tick.toFixed(2)}</text>
          </g>)}
          <line x1={x(0)} y1={y(0)} x2={x(1)} y2={y(1)} stroke="var(--line)" strokeDasharray="4 4" />
          {series.map((item) => {
            const bins = (metrics[item.id]?.calibration_curve || []).filter((bin) => bin.count > 0);
            if (!bins.length) return null;
            const points = bins.map((bin) => `${x(bin.mean_predicted)},${y(bin.observed_rate)}`).join(' ');
            return <g key={item.id}>
              <polyline points={points} fill="none" stroke={item.color} strokeWidth="2" />
              {bins.map((bin) => <circle key={`${item.id}-${bin.bin}`} cx={x(bin.mean_predicted)} cy={y(bin.observed_rate)} r="3" fill={item.color} />)}
            </g>;
          })}
        </svg>
        <p className="chart-axis-label">Predicted win probability</p>
      </div>
      <ul className="chart-legend" aria-label="Calibration chart series">
        {series.map((item) => <li key={item.id}><span className="legend-mark" style={{ backgroundColor: item.color }} />{item.label}</li>)}
        <li><span className="legend-line" />Perfect calibration</li>
      </ul>
    </div>
  );
}

export default function AccuracyPage() {
  const backtest = useQuery({ queryKey: ['backtest'], queryFn: ({ signal }) => api.backtest(signal) });
  if (backtest.isLoading) return <main className="page-shell"><RequestState kind="loading" message="Loading the out-of-sample backtest…" /></main>;
  if (backtest.isError) return <main className="page-shell"><RequestState kind="error" message={`The backtest could not be loaded. ${explainRequestError(backtest.error)} Check that the backend is running and that prediction artifacts have been generated.`} actionLabel="Try again" onAction={() => { void backtest.refetch(); }} /></main>;
  if (!backtest.data?.predictions.length) return <main className="page-shell"><RequestState kind="empty" message="There are no saved walk-forward predictions to show. Run the backend training and backtest script, then refresh this page." /></main>;

  const report = backtest.data;
  const methods = [
    { key: 'model', label: 'Ranking model' },
    { key: 'grid', label: 'Grid order' },
    { key: 'championship', label: 'Championship order' },
    { key: 'grid_slot', label: 'Grid-slot history' },
  ] as const;

  return (
    <div className="page-shell">
      <section className="page-heading">
        <p className="eyebrow">Walk-forward · out of sample</p>
        <h1>Accuracy</h1>
        <p className="lead">Each race was predicted using earlier races only. The report includes losses as well as wins.</p>
      </section>
      <section className="content-section">
        <div className="section-heading-row"><h2>Overall results</h2><p className="muted-text">{report.evaluated_races} races · generated {report.generated_at ? new Date(report.generated_at).toLocaleDateString() : 'date unavailable'}</p></div>
        <p className="report-note">{report.conclusion}</p>
        <div className="table-scroll">
          <table className="data-table metric-table">
            <caption>Out-of-sample model and all baseline metrics</caption>
            <thead><tr><th scope="col">Method</th><th scope="col">Races</th><th scope="col">Spearman</th><th scope="col">Top-three hit rate</th><th scope="col">Winner log loss</th><th scope="col">Winner Brier score</th></tr></thead>
            <tbody>{methods.map((method) => {
              const row = report.metrics[method.key];
              return <tr key={method.key}>
                <th scope="row">{method.label}</th>
                <td className="num">{row.races}</td>
                <td className="num">{decimal(row.spearman_rank_correlation)}</td>
                <td className="num">{percent(row.top3_hit_rate)}</td>
                <td className="num">{decimal(row.winner_log_loss)}</td>
                <td className="num">{decimal(row.winner_brier_score)}</td>
              </tr>;
            })}</tbody>
          </table>
        </div>
        <p className="note-text">Lower log loss and Brier score are better. Grid-slot history reports earlier-race outcome frequencies by starting position. {report.warmup_grid_races ?? 0} early races used grid order until there was enough earlier data to fit LambdaRank. Qualifying gap timing was available for {percent(report.qualifying_gap_coverage)} of entries ({percent(report.qualifying_gap_source_coverage?.jolpica_dump ?? 0)} from the Jolpica dump and {percent(report.qualifying_gap_source_coverage?.fastf1 ?? 0)} from FastF1). Selected model features: {(report.selected_features || []).join(', ')}.</p>
      </section>
      <section className="content-section">
        <div className="section-heading-row"><h2>Feature checks</h2><p className="muted-text">Each candidate was added alone to the core feature set and evaluated out of sample</p></div>
        <div className="table-scroll">
          <table className="data-table metric-table">
            <caption>Metric change against the core set; lower loss and Brier, higher top-three rate are better</caption>
            <thead><tr><th scope="col">Added feature</th><th scope="col">Decision</th><th scope="col">Spearman</th><th scope="col">Top-three hit rate</th><th scope="col">Winner log loss</th><th scope="col">Winner Brier</th><th scope="col">Log-loss change</th><th scope="col">Brier change</th><th scope="col">Top-three change</th></tr></thead>
            <tbody>
              {report.core_feature_metrics && <tr><th scope="row">Core feature set</th><td>Control</td><td className="num">{decimal(report.core_feature_metrics.spearman_rank_correlation)}</td><td className="num">{percent(report.core_feature_metrics.top3_hit_rate)}</td><td className="num">{decimal(report.core_feature_metrics.winner_log_loss)}</td><td className="num">{decimal(report.core_feature_metrics.winner_brier_score)}</td><td className="num">—</td><td className="num">—</td><td className="num">—</td></tr>}
              {(report.feature_experiments || []).map((item) => <tr key={item.feature}>
              <th scope="row">Core + {item.feature}</th><td>{item.selected ? 'Kept' : 'Not kept'}</td>
              <td className="num">{decimal(item.spearman_rank_correlation)}</td>
              <td className="num">{percent(item.top3_hit_rate)}</td>
              <td className="num">{decimal(item.winner_log_loss)}</td>
              <td className="num">{decimal(item.winner_brier_score)}</td>
              <td className="num">{decimal(item.delta_winner_log_loss)}</td>
              <td className="num">{decimal(item.delta_winner_brier_score)}</td>
              <td className="num">{decimal(item.delta_top3_hit_rate)}</td>
            </tr>)}
              {report.selected_feature_metrics && <tr><th scope="row">Selected combined set</th><td>{report.combined_feature_set_kept ? 'Kept' : 'Core only'}</td><td className="num">{decimal(report.selected_feature_metrics.spearman_rank_correlation)}</td><td className="num">{percent(report.selected_feature_metrics.top3_hit_rate)}</td><td className="num">{decimal(report.selected_feature_metrics.winner_log_loss)}</td><td className="num">{decimal(report.selected_feature_metrics.winner_brier_score)}</td><td className="num">—</td><td className="num">—</td><td className="num">—</td></tr>}
            </tbody>
          </table>
        </div>
        <p className="note-text">Coverage: driver DNF {percent(report.feature_coverage?.dnf_rate)}, constructor DNF {percent(report.feature_coverage?.constructor_dnf_rate)}, circuit grid and finish history {percent(report.feature_coverage?.grid_finish_delta_circuit)}, constructor race pace {percent(report.feature_coverage?.constructor_pace_delta)}, wet-race form {percent(report.feature_coverage?.wet_form)}. The selected combined set {report.combined_feature_set_kept ? 'improved all three probability checks' : 'did not improve all three probability checks'}.</p>
      </section>
      <section className="content-section">
        <div className="section-heading-row"><h2>Winner calibration</h2><p className="muted-text">Observed win frequency by predicted probability bin</p></div>
        <CalibrationChart metrics={report.metrics} />
      </section>
      <section className="content-section">
        <div className="section-heading-row"><h2>Race-by-race results</h2><p className="muted-text">Top-three drivers predicted correctly out of three</p></div>
        <div className="table-scroll">
          <table className="data-table race-results-table">
            <caption>Walk-forward top-three hits by race, compared with both baselines</caption>
            <thead><tr><th scope="col">Season</th><th scope="col">Round</th><th scope="col">Model source</th><th scope="col">Model hits</th><th scope="col">Grid hits</th><th scope="col">Championship hits</th><th scope="col">Grid-slot hits</th><th scope="col">Spearman · model</th><th scope="col">Spearman · grid</th><th scope="col">Spearman · championship</th><th scope="col">Spearman · grid-slot</th></tr></thead>
            <tbody>{report.predictions.map((race) => {
              const score = scoreRace(race);
              return <tr key={`${race.season}-${race.round}`}>
                <td className="num">{race.season}</td><td className="num">{race.round}</td><td>{race.model_fitted === false ? 'Grid warm-up' : 'LambdaRank'}</td>
                <td className="num">{score.modelTop3}/3</td><td className="num">{score.gridTop3}/3</td><td className="num">{score.championshipTop3}/3</td><td className="num">{score.gridSlotTop3}/3</td>
                <td className="num">{decimal(score.modelSpearman)}</td><td className="num">{decimal(score.gridSpearman)}</td><td className="num">{decimal(score.championshipSpearman)}</td><td className="num">{decimal(score.gridSlotSpearman)}</td>
              </tr>;
            })}</tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
