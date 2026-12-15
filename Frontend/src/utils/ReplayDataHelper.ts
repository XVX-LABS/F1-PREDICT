import { RaceTimeline } from '../types/domain';
import { DriverMetadata, TelemetrySample } from './ReplayEngine';

export function transformTimelineData(timeline: RaceTimeline): {
  metadata: DriverMetadata[];
  telemetry: Record<string, TelemetrySample[]>;
} {
  const telemetry: Record<string, TelemetrySample[]> = {};
  for (const frame of timeline.telemetry ?? []) {
    const id = frame.driver_id;
    telemetry[id] ||= [];
    telemetry[id].push({
      t: Number(frame.t || 0),
      lap: Number((frame as { lap?: number }).lap || 1),
      progress: Number.isFinite(frame.rel_dist) ? Number(frame.rel_dist || 0) : 0,
      speed: Number.isFinite(frame.speed) ? Number(frame.speed || 0) : 0,
      throttle: Number.isFinite(frame.throttle) ? Number(frame.throttle || 0) : 0,
      brake: Number.isFinite(frame.brake) ? Number(frame.brake || 0) : 0,
      gear: Number.isFinite(frame.gear) ? Number(frame.gear || 1) : 1,
      drs: Number(frame.drs || 0) > 0,
      isPitting: Boolean((frame as { is_pitting?: boolean }).is_pitting),
    });
  }
  const metadata = Object.keys(telemetry).map((id) => ({
    id,
    number: 0,
    name: id,
    team: '',
    teamColor: 'var(--muted)',
    grid: 0,
  }));
  return { metadata, telemetry };
}
