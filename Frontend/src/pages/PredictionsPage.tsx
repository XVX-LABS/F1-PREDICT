import { useQuery } from '@tanstack/react-query';
import { api, driverLabel, explainRequestError } from '../api/client';
import RequestState from '../components/RequestState';
import { percent } from '../utils/backtest';

export default function PredictionsPage() {
  const next = useQuery({ queryKey: ['next-prediction'], queryFn: ({ signal }) => api.nextPrediction(signal) });
  const backtest = useQuery({ queryKey: ['backtest'], queryFn: ({ signal }) => api.backtest(signal) });
  const drivers = useQuery({ queryKey: ['drivers'], queryFn: ({ signal }) => api.drivers(signal) });
  const schedule = useQuery({
    queryKey: ['races', next.data?.season],
    queryFn: ({ signal }) => api.races(next.data!.season, signal),
    enabled: next.data !== undefined,
  });
  const recent = backtest.data?.predictions.slice(-12) ?? [];
  const recentModel = recent.length ? recent.reduce((sum, item) => sum + (item.model.slice().sort((a, b) => a.expected_position - b.expected_position).slice(0, 3)
    .filter((row) => item.actual.some((actual) => actual.driver_id === row.driver_id && actual.finish_position <= 3)).length / 3), 0) / recent.length : null;
  const recentGrid = recent.length ? recent.reduce((sum, item) => sum + (item.grid.slice().sort((a, b) => a.expected_position - b.expected_position).slice(0, 3)
    .filter((row) => item.actual.some((actual) => actual.driver_id === row.driver_id && actual.finish_position <= 3)).length / 3), 0) / recent.length : null;
  const race = schedule.data?.find((item) => item.season === next.data?.season && item.round === next.data?.round);

  return (
    <div className="page-shell">
      <section className="page-heading">
        <p className="eyebrow">F1 race forecasts</p>
        <h1>Predictions</h1>
        <p className="lead">Race order and probabilities from the walk-forward ranking model.</p>
      </section>

      {next.isLoading && <RequestState kind="loading" message="Loading the next race forecast…" />}
      {next.isError && <RequestState kind="error" message={`The next forecast could not be loaded. ${explainRequestError(next.error)} Check that the backend is running and has current qualifying data.`} actionLabel="Try again" onAction={() => { void next.refetch(); }} />}
      {next.data && (
        <>
          <section className="next-race-section">
            <div>
              <p className="section-label">Next race</p>
              <h2>{race?.name || `Round ${next.data.round}`}</h2>
              <p className="muted-text">{race?.circuit ? `${race.circuit} · ` : ''}Round {next.data.round}, {next.data.season}{race?.race_date ? ` · ${race.race_date}` : ''}</p>
            </div>
            <div className="recent-comparison" aria-label="Recent top-three hit rate comparison">
              <p className="section-label">Top-three hits · latest {recent.length} held-out races</p>
              {backtest.isLoading && <p className="muted-text">Loading recent results…</p>}
              {backtest.isError && <p className="error-text">Recent backtest results could not be loaded. Retry on the Accuracy page.</p>}
              {backtest.data && <div className="comparison-values">
                <p><span>Model</span><strong className="num">{percent(recentModel)}</strong></p>
                <p><span>Grid order</span><strong className="num">{percent(recentGrid)}</strong></p>
              </div>}
              {backtest.data && recent.length === 0 && <p className="muted-text">There are no held-out races to compare yet.</p>}
            </div>
          </section>

          {next.data.predictions.length === 0 ? <RequestState kind="empty" message="The backend has no drivers in this forecast yet. Check again after qualifying data is available." /> : (
            <div className="table-scroll">
              <table className="data-table predictions-table">
                <caption>Predicted finishing order and outcome probabilities</caption>
                <thead><tr><th scope="col">Pos.</th><th scope="col">Driver</th><th scope="col">Win</th><th scope="col">Podium</th><th scope="col">Top 10</th></tr></thead>
                <tbody>
                  {next.data.predictions.slice().sort((a, b) => a.expected_position - b.expected_position).map((row, index) => (
                    <tr key={row.driver_id} className={index === 0 ? 'leader-row' : undefined}>
                      <td className="num">{row.expected_position.toFixed(1)}</td>
                      <th scope="row">{driverLabel(row.driver_id, drivers.data)}</th>
                      <td className="num">{percent(row.win_probability)}</td>
                      <td className="num">{percent(row.podium_probability)}</td>
                      <td className="num">{percent(row.top10_probability)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {drivers.isError && <p className="muted-text note-text">Driver names are unavailable from the backend; IDs are shown.</p>}
        </>
      )}
    </div>
  );
}
