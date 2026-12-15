import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, explainRequestError } from '../api/client';
import RequestState from '../components/RequestState';

type DriverStats = { starts: number; wins: number; podiums: number; finishTotal: number };

export default function DriversPage() {
  const drivers = useQuery({ queryKey: ['drivers'], queryFn: ({ signal }) => api.drivers(signal) });
  const backtest = useQuery({ queryKey: ['backtest'], queryFn: ({ signal }) => api.backtest(signal) });

  const analysis = useMemo(() => {
    const stats = new Map<string, DriverStats>();
    const teamRosters = new Map<string, { name: string; drivers: string[] }>();
    if (!backtest.data || !drivers.data) return { driverRows: [], teamRows: [] };
    for (const race of backtest.data.predictions) {
      for (const result of race.actual) {
        const key = result.driver_id.toLowerCase();
        const driverStats = stats.get(key) ?? { starts: 0, wins: 0, podiums: 0, finishTotal: 0 };
        driverStats.starts += 1;
        driverStats.wins += Number(result.finish_position === 1);
        driverStats.podiums += Number(result.finish_position <= 3);
        driverStats.finishTotal += result.finish_position;
        stats.set(key, driverStats);

      }
    }
    for (const driver of drivers.data) {
      const teamId = driver.constructor_id || 'unassigned';
      const team = teamRosters.get(teamId) ?? { name: driver.constructors?.name || teamId, drivers: [] };
      team.drivers.push(driver.name);
      teamRosters.set(teamId, team);
    }
    const driverRows = drivers.data.map((driver) => {
      const row = stats.get(driver.id.toLowerCase()) ?? { starts: 0, wins: 0, podiums: 0, finishTotal: 0 };
      return { ...driver, ...row, averageFinish: row.starts ? row.finishTotal / row.starts : null };
    }).sort((a, b) => b.wins - a.wins || b.podiums - a.podiums || a.name.localeCompare(b.name));
    const teamRows = [...teamRosters.values()].sort((a, b) => a.name.localeCompare(b.name));
    return { driverRows, teamRows };
  }, [backtest.data, drivers.data]);

  if (drivers.isLoading || backtest.isLoading) return <main className="page-shell"><RequestState kind="loading" message="Loading driver and team results…" /></main>;
  if (drivers.isError || backtest.isError) {
    const message = drivers.isError ? explainRequestError(drivers.error) : backtest.error ? explainRequestError(backtest.error) : 'Unknown request error.';
    return <main className="page-shell"><RequestState kind="error" message={`Driver analysis could not be loaded. ${message} Check the backend connection and try again.`} actionLabel="Try again" onAction={() => { void drivers.refetch(); void backtest.refetch(); }} /></main>;
  }
  if (!drivers.data?.length || !backtest.data?.predictions.length) {
    return <main className="page-shell"><RequestState kind="empty" message="The backend returned no driver records or evaluated race results for 2018 onward." actionLabel="Refresh data" onAction={() => { void drivers.refetch(); void backtest.refetch(); }} /></main>;
  }

  return (
    <div className="page-shell">
      <section className="page-heading">
        <p className="eyebrow">2018 onward · completed races</p>
        <h1>Drivers</h1>
        <p className="lead">Wins, podiums and finishing positions calculated from the backend’s held-out race results.</p>
      </section>
      <section className="content-section">
        <div className="section-heading-row"><h2>Driver results</h2><p className="muted-text">{backtest.data.evaluated_races} evaluated races</p></div>
        <div className="table-scroll">
          <table className="data-table">
            <caption>Driver results from held-out races since 2018</caption>
            <thead><tr><th scope="col">Driver</th><th scope="col">Team</th><th scope="col">Starts</th><th scope="col">Wins</th><th scope="col">Podiums</th><th scope="col">Avg. finish</th></tr></thead>
            <tbody>{analysis.driverRows.map((driver) => (
              <tr key={driver.id}>
                <th scope="row">{driver.name}</th>
                <td>{driver.constructors?.name || 'No team record'}</td>
                <td className="num">{driver.starts}</td>
                <td className="num">{driver.wins}</td>
                <td className="num">{driver.podiums}</td>
                <td className="num">{driver.averageFinish == null ? '—' : driver.averageFinish.toFixed(1)}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      </section>
      <section className="content-section">
        <div className="section-heading-row"><h2>Team roster</h2><p className="muted-text">Current teams reported by the backend</p></div>
        <p className="note-text roster-note">Historical constructor results are not exposed by the backend. Driver records above remain attributed to each driver.</p>
        {analysis.teamRows.length ? <div className="table-scroll">
          <table className="data-table">
            <caption>Current constructor assignments and driver roster</caption>
            <thead><tr><th scope="col">Team</th><th scope="col">Drivers</th><th scope="col">Roster size</th></tr></thead>
            <tbody>{analysis.teamRows.map((team) => (
              <tr key={team.name}>
                <th scope="row">{team.name}</th><td>{team.drivers.join(', ')}</td><td className="num">{team.drivers.length}</td>
              </tr>
            ))}</tbody>
          </table>
        </div> : <RequestState kind="empty" message="The backend has no team assignments for these drivers." />}
      </section>
    </div>
  );
}
