import { HttpClient } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable, tap } from 'rxjs';
import { environment } from '../environments/environment';

export type Colour = 'green' | 'yellow' | 'red' | 'grey';
export type RunState = 'queued' | 'running' | 'done' | 'failed';

export interface Evidence {
  block_ids: string[];
  quote: string | null;
  location: Location | null;
}
export interface Location {
  kind: string;
  page?: number;
  x0?: number;
  y0?: number;
  x1?: number;
  y1?: number;
}
export interface Candidate {
  field: string;
  raw: string | null;
  value: unknown;
  engine: string;
  evidence: Evidence[];
  rejected_reason: string | null;
  cost_usd: string;
}
export interface PathStep {
  step: string;
  status: 'used' | 'skipped' | 'failed';
  detail: string | null;
}
export interface CheckResult {
  check: string;
  passed: boolean;
  detail: string;
  warn: boolean;
}
export interface FieldResult {
  field: string;
  type: string;
  value: unknown;
  raw: string | null;
  color: Colour | null;
  reason: string | null;
  confidence: { rate: number; support: number; pattern: string } | null;
  candidates: Candidate[];
  path: PathStep[];
  checks: CheckResult[];
  evidence: Evidence[];
}
export interface RunResult {
  document_id: string;
  document_type: string;
  schema_id: string;
  system: string;
  fields: Record<string, FieldResult>;
  cost_usd: string;
  ms: number;
  error: string | null;
  warnings: string[];
  ai_calls: Record<string, number>;
  ai_cost_usd: Record<string, string>;
  custom: string[];
  classification: { type: string | null; detail?: string } | null;
}
export interface RunEvent {
  id: number;
  step: string;
  kind: 'started' | 'finished' | 'failed' | 'skipped';
  at: string;
  ms: number;
  cost_usd: string;
  ai_calls: number;
  code: string | null;
}
export interface Run {
  id: string;
  file_id: string;
  options: { type: string | null; engines: string; ocr: boolean; questions: Question[] };
  state: RunState;
  attempts: number;
  created_at: string;
  finished_at: string | null;
  error_code: string | null;
  result: RunResult | null;
  events: RunEvent[];
  questions: { position: number; text: string; answer_type: string }[];
}
export interface RunRow {
  id: string;
  file_id: string;
  name: string;
  state: RunState;
  attempts: number;
  created_at: string;
  error_code: string | null;
  cost_usd: string | null;
  ms: string | null;
  document_type: string | null;
}
export interface Question {
  text: string;
  as: string;
}
export interface Sample {
  name: string;
  file: string;
  title: string;
  type: string | null;
  note: string;
  questions: Question[];
}
export interface Block {
  id: string;
  kind: string;
  text: string;
  location: Location;
  origin: string;
  hidden: boolean;
}
export interface SavedDocument {
  pages: number;
  media_type: string;
  blocks: Block[];
}
export interface Health {
  db: boolean;
  worker_seen_seconds_ago: number | null;
  inline_jobs: boolean;
  paid_ai: boolean;
  ledger_usd: string | null;
  ceiling_usd: string;
  model: string;
  public: boolean;
  ai_runs_left_today: number | null;
}
export interface SchemaInfo {
  id: string;
  key: string;
  origin: string;
  fields: { name: string; type: string }[];
}
export interface Draft {
  name: string;
  key: string | null;
  fields: string[];
  error: string | null;
}
export interface Report {
  rates: {
    fingerprint: Record<string, string>;
    runs: string[];
    levels: number;
    patterns: { level: string; right: number; total: number }[];
  } | null;
  results: string[];
}

@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);
  readonly base = environment.apiBase;
  /** The live demo: no uploads or approvals, a few AI runs per visitor. Set from each health answer. */
  readonly publicMode = signal(false);
  readonly aiRunsLeftToday = signal<number | null>(null);

  health(): Observable<Health> {
    return this.http.get<Health>(`${this.base}/health`).pipe(
      tap((h) => {
        this.publicMode.set(!!h.public);
        this.aiRunsLeftToday.set(h.ai_runs_left_today ?? null);
      }),
    );
  }
  samples(): Observable<Sample[]> {
    return this.http.get<Sample[]>(`${this.base}/samples`);
  }
  runSample(name: string): Observable<Run> {
    return this.http.post<Run>(`${this.base}/samples/${name}/run`, {});
  }
  upload(file: File): Observable<{ id: string; name: string }> {
    const form = new FormData();
    form.append('file', file);
    return this.http.post<{ id: string; name: string }>(`${this.base}/files`, form);
  }
  startRun(body: { file_id: string; type: string | null; engines: string; ocr: boolean }): Observable<Run> {
    return this.http.post<Run>(`${this.base}/runs`, body);
  }
  runs(): Observable<RunRow[]> {
    return this.http.get<RunRow[]>(`${this.base}/runs`);
  }
  run(id: string): Observable<Run> {
    return this.http.get<Run>(`${this.base}/runs/${id}`);
  }
  document(id: string): Observable<SavedDocument> {
    return this.http.get<SavedDocument>(`${this.base}/runs/${id}/document`);
  }
  ask(id: string, questions: Question[]): Observable<Run> {
    return this.http.post<Run>(`${this.base}/runs/${id}/questions`, { questions });
  }
  retry(id: string): Observable<Run> {
    return this.http.post<Run>(`${this.base}/runs/${id}/retry`, {});
  }
  pageUrl(fileId: string, page: number): string {
    return `${this.base}/files/${fileId}/pages/${page}.png`;
  }
  eventsUrl(id: string): string {
    return `${this.base}/runs/${id}/events?stream=1`;
  }
  schemas(): Observable<SchemaInfo[]> {
    return this.http.get<SchemaInfo[]>(`${this.base}/schemas`);
  }
  drafts(): Observable<Draft[]> {
    return this.http.get<Draft[]>(`${this.base}/schemas/drafts`);
  }
  approve(name: string, typeId: string): Observable<{ saved: string; warning: string | null }> {
    return this.http.post<{ saved: string; warning: string | null }>(
      `${this.base}/schemas/drafts/${name}/approve`,
      { type_id: typeId },
    );
  }
  report(): Observable<Report> {
    return this.http.get<Report>(`${this.base}/report`);
  }
  resultDoc(name: string): Observable<string> {
    return this.http.get(`${this.base}/report/results/${name}`, { responseType: 'text' });
  }
}

/** Plain words for the engine's reasons and steps. */
export const REASON_WORDS: Record<string, string> = {
  confirmed: 'Confirmed by a check',
  likely: 'Likely right',
  readings_disagree: 'Readings disagree',
  document_does_not_add_up: "The document doesn't add up",
  may_be_misread: 'May be misread',
  not_in_document: 'Not in the document',
  files_disagree: 'Files disagree',
};
export const STEP_WORDS: Record<string, string> = {
  classify: 'Type',
  native: 'Native',
  ocr: 'OCR',
  rules: 'Rules',
  column_map: 'Columns',
  ai_text: 'Text AI',
  ai_vision: 'Vision',
  checks: 'Checks',
  cap: 'Held',
};
export const COLOUR_WORDS: Record<Colour, string> = {
  green: 'Measured right',
  yellow: 'Check this',
  red: 'Likely wrong',
  grey: 'Not found',
};

export function shown(value: unknown): string {
  if (value === null || value === undefined) return '—';
  if (Array.isArray(value)) return `${value.length} rows`;
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}
