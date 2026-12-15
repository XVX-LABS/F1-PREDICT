import { useEffect, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, explainRequestError } from '../api/client';
import RequestState from '../components/RequestState';
import { useReplay } from '../hooks/useReplay';

function formatClock(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

export default function ReplayPage() {
  const availability = useQuery({ queryKey: ['replay-availability'], queryFn: ({ signal }) => api.replayAvailability(signal) });
  const bahrainRaces = useMemo(() => (availability.data?.available ?? []).filter((id) => id.toLowerCase().includes('bahrain')), [availability.data]);
  const [selectedRace, setSelectedRace] = useState('');

  useEffect(() => {
    if (bahrainRaces.length && !bahrainRaces.includes(selectedRace)) setSelectedRace(bahrainRaces[0]);
  }, [bahrainRaces, selectedRace]);

  const replay = useReplay(selectedRace);
  const drivers = Object.values(replay.state?.drivers ?? {}).sort((a, b) => a.position - b.position);
  const path = replay.trackPath.map((point, index) => `${index ? 'L' : 'M'} ${point.x * 1000} ${point.y * 560}`).join(' ');

  return (
    <div className="page-shell">
      <section className="page-heading">
        <p className="eyebrow">Telemetry replay</p>
        <h1>Replay</h1>
        <p className="lead">Replay uses the existing telemetry engine. Only Bahrain events reported by the backend can be selected.</p>
      </section>

      {availability.isLoading && <RequestState kind="loading" message="Checking which races have telemetry…" />}
      {availability.isError && <RequestState kind="error" message={`Race availability could not be loaded. ${explainRequestError(availability.error)} Check the backend connection and try again.`} actionLabel="Try again" onAction={() => { void availability.refetch(); }} />}
      {availability.data && !bahrainRaces.length && <RequestState kind="empty" message="The backend does not report a Bahrain replay. No race is selectable until telemetry is available." actionLabel="Check again" onAction={() => { void availability.refetch(); }} />}

      {availability.data && bahrainRaces.length > 0 && (
        <>
          <section className="content-section replay-availability">
            <div><p className="section-label">Telemetry available</p><h2>Bahrain</h2><p className="muted-text">{bahrainRaces.length} Bahrain event{bahrainRaces.length === 1 ? '' : 's'} reported by the API. Other races are not selectable.</p></div>
            {bahrainRaces.length > 1 && <label className="select-field">Bahrain event
              <select value={selectedRace} onChange={(event) => setSelectedRace(event.target.value)}>
                {bahrainRaces.map((id) => <option key={id} value={id}>{id}</option>)}
              </select>
            </label>}
          </section>

          {replay.loading && <RequestState kind="loading" message="Loading Bahrain telemetry…" />}
          {replay.error && <RequestState kind="error" message={`${replay.error} Check that the race telemetry is available on the backend, then reload.`} actionLabel="Reload replay" onAction={() => window.location.reload()} />}
          {!replay.loading && !replay.error && !replay.state && <RequestState kind="empty" message="The Bahrain timeline has not loaded yet." />}

          {replay.state && (
            <section className="content-section replay-workspace">
              <div className="replay-toolbar">
                <div><p className="section-label">Lap</p><p className="lap-count num">{replay.state.currentLap} <span>of {replay.state.totalLaps}</span></p></div>
                <div className="replay-actions">
                  {replay.playing
                    ? <button className="button-secondary" onClick={() => replay.setPlaying(false)}>Pause</button>
                    : <button className="button-primary" onClick={() => replay.setPlaying(true)}>Play</button>}
                  <div className="speed-options" aria-label="Replay speed">
                    {[1, 2, 5].map((speed) => <button key={speed} className={replay.speed === speed ? 'speed-option is-selected' : 'speed-option'} aria-pressed={replay.speed === speed} onClick={() => replay.setSpeed(speed)}>{speed}×</button>)}
                  </div>
                </div>
              </div>

              <div className="replay-map" aria-label="Telemetry position view">
                <svg viewBox="0 0 1000 560" role="img" aria-label="Bahrain driver positions on track">
                  {path && <path d={path} fill="none" stroke="var(--line)" strokeWidth="8" strokeLinejoin="round" strokeLinecap="round" />}
                  {drivers.map((driver, index) => <circle key={driver.id} cx={driver.x * 1000} cy={driver.y * 560} r={index === 0 ? 9 : 6} fill={index === 0 ? 'var(--red)' : 'var(--muted)'}>
                    <title>{driver.id}, position {driver.position}</title>
                  </circle>)}
                </svg>
                {!drivers.length && <p className="muted-text">The timeline loaded but has no driver positions at this time.</p>}
              </div>

              <div className="replay-seek">
                <label htmlFor="replay-time">Race time</label>
                <input id="replay-time" type="range" min="0" max={replay.maxTime || 1} step="0.1" value={replay.currentTime} onChange={(event) => replay.setCurrentTime(Number(event.target.value))} />
                <span className="num">{formatClock(replay.currentTime)} / {formatClock(replay.maxTime)}</span>
              </div>

              <div className="table-scroll">
                <table className="data-table">
                  <caption>Current replay positions and telemetry</caption>
                  <thead><tr><th scope="col">Pos.</th><th scope="col">Driver ID</th><th scope="col">Lap</th><th scope="col">Speed</th><th scope="col">Gap</th></tr></thead>
                  <tbody>{drivers.map((driver) => <tr key={driver.id}>
                    <td className="num">{driver.position}</td><th scope="row">{driver.id}</th><td className="num">{driver.lap}</td><td className="num">{driver.speed.toFixed(0)} km/h</td><td className="num">{driver.gapToLeader.toFixed(1)} s</td>
                  </tr>)}</tbody>
                </table>
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
