import { FieldResult, RunResult } from '../api.service';
import { ALL_STEPS } from '../run-view/words';

/**
 * The replay of a saved run. The run's events time only two coarse steps (read, extract), so the replay is built
 * from each value's own path: a value appears at the station of the engine whose reading was kept, and its colour
 * shows once the checks have run.
 */

export const STATIONS = [...ALL_STEPS, 'colour'];
export const ENGINE_STATION: Record<string, string> = {
  native: 'native',
  rules: 'rules',
  column_map: 'column_map',
  text_ai: 'ai_text',
  vision_ai: 'ai_vision',
};
const USED_MS = 1500;
const SKIPPED_MS = 400;
const PER_VALUE_MS = 450;

export interface Beat {
  station: string;
  used: boolean;
  /** Why the station did nothing on this run, from the values' paths. */
  why: string;
  at: number;
  ms: number;
}

/** The station of the engine whose reading became the value; an unread value appears when the checks settle. */
export function stationOf(f: FieldResult): string {
  const want = JSON.stringify(f.value);
  const kept = f.candidates.find((c) => !c.rejected_reason && JSON.stringify(c.value) === want);
  return (kept && ENGINE_STATION[kept.engine]) || 'checks';
}

export function timeline(run: RunResult): Beat[] {
  const fields = Object.values(run.fields);
  let at = 0;
  return STATIONS.map((station) => {
    let used = station === 'colour' || station === 'checks';
    let why = '';
    if (station === 'classify') used = !!run.classification?.type;
    else if (!used) {
      used = fields.some((f) => f.path.some((s) => s.step === station && s.status === 'used'));
      if (!used)
        why =
          fields.flatMap((f) => f.path.filter((s) => s.step === station && s.detail)).at(0)
            ?.detail ?? '';
    }
    // a station whose values appear one after another gets the time to show each
    const arriving = fields.filter((f) => stationOf(f) === station).length;
    const ms = used ? Math.max(USED_MS, arriving * PER_VALUE_MS) : SKIPPED_MS;
    const beat = { station, used, why, at, ms };
    at += ms;
    return beat;
  });
}

export function replayMs(beats: Beat[]): number {
  const last = beats.at(-1);
  return last ? last.at + last.ms : 0;
}

function beatOf(beats: Beat[], station: string): Beat | undefined {
  return beats.find((b) => b.station === station);
}

/**
 * When each value appears: values read at the same station arrive one after another across its beat, so each
 * one's note is on screen for a moment. Keyed by field name.
 */
export function appearances(run: RunResult, beats: Beat[]): Map<string, number> {
  const out = new Map<string, number>();
  for (const beat of beats) {
    const arriving = Object.values(run.fields).filter((f) => stationOf(f) === beat.station);
    arriving.forEach((f, i) => out.set(f.field, beat.at + (i * beat.ms) / arriving.length));
  }
  return out;
}

/** Values' colours show from the colour station on; before that they are drawn neutral. */
export function colouredAt(t: number, beats: Beat[]): boolean {
  return t >= (beatOf(beats, 'colour')?.at ?? 0);
}

/** The station lit at time t, if any. */
export function currentStation(t: number, beats: Beat[]): string | null {
  return beats.find((b) => t >= b.at && t < b.at + b.ms)?.station ?? null;
}
