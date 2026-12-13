import { DatePipe } from '@angular/common';
import { Component, OnDestroy, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, RunRow, Sample, SchemaInfo } from './api.service';

@Component({
  selector: 'app-runs',
  imports: [RouterLink, FormsModule, DatePipe],
  template: `
    <div class="grid gap-10 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      <section aria-labelledby="start">
        <h1 id="start" class="text-2xl font-semibold tracking-tight">Read a document</h1>
        <p class="mt-2 text-muted max-w-prose">
          Each value comes back with a colour: green only when a check confirms it and this kind of evidence was
          measured right at least 99% of the time. Everything else says why it needs a look.
        </p>

        @if (api.publicMode()) {
          <p class="mt-4 rounded-md border border-rule bg-sheet px-4 py-3 text-sm max-w-prose" role="note">
            This is the public demo: run a sample, then ask your own questions about it. Uploads are off.
            @if (api.aiRunsLeftToday() !== null) {
              {{ api.aiRunsLeftToday() }} AI runs left today for everyone.
            }
          </p>
        } @else {
        <label
          class="mt-6 flex flex-col items-center justify-center gap-2 rounded-md border-2 border-dashed px-6 py-10 text-center cursor-pointer"
          [class.border-action]="dragging()"
          [class.bg-sheet]="dragging()"
          [class.border-rule]="!dragging()"
          (dragover)="$event.preventDefault(); dragging.set(true)"
          (dragleave)="dragging.set(false)"
          (drop)="drop($event)"
        >
          <span class="font-medium">Drop a file here, or choose one</span>
          <span class="text-sm text-muted">PDF, scan or photo, Word, Excel, CSV, XML or HTML, up to 25 MB</span>
          <input type="file" class="sr-only" (change)="picked($event)" />
        </label>

        <div class="mt-4 flex flex-wrap items-end gap-4 text-sm">
          <label class="flex flex-col gap-1">
            <span class="text-muted">Document type</span>
            <select [(ngModel)]="type" class="rounded border border-rule bg-sheet px-2 py-1.5">
              <option [ngValue]="null">Work it out</option>
              @for (s of schemas(); track s.id) {
                <option [ngValue]="s.id">{{ s.id.replaceAll('_', ' ') }}</option>
              }
            </select>
          </label>
          <label class="flex flex-col gap-1">
            <span class="text-muted">Reading</span>
            <select [(ngModel)]="engines" class="rounded border border-rule bg-sheet px-2 py-1.5">
              <option value="vision">Code, then text AI and vision where needed</option>
              <option value="text">Code, then text AI where needed</option>
              <option value="rules">Code only, no AI</option>
            </select>
          </label>
        </div>
        }
        @if (message()) {
          <p class="mt-3 text-sm text-bad" role="alert">{{ message() }}</p>
        }

        <h2 class="mt-10 text-lg font-semibold">{{ api.publicMode() ? 'Samples' : 'Or try a sample' }}</h2>
        <p class="text-sm text-muted">Made-up documents. Their AI answers are recorded, so they run at no cost.</p>
        <ul class="mt-3 divide-y divide-rule border-y border-rule">
          @for (s of samples(); track s.name) {
            <li class="flex items-center gap-4 py-3">
              <div class="min-w-0">
                <p class="font-medium">{{ s.title }}</p>
                <p class="text-sm text-muted">{{ s.note }}</p>
              </div>
              <button
                type="button"
                class="ml-auto shrink-0 rounded bg-action px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
                [disabled]="busy()"
                (click)="sample(s)"
              >
                Run
              </button>
            </li>
          } @empty {
            <li class="py-3 text-sm text-muted">No samples found in samples/samples.yaml.</li>
          }
        </ul>
      </section>

      <section aria-labelledby="recent">
        <h2 id="recent" class="text-lg font-semibold">Runs</h2>
        <table class="mt-3 w-full text-sm">
          <thead class="text-left text-muted">
            <tr class="border-b border-rule">
              <th class="py-2 font-normal">File</th>
              <th class="py-2 font-normal">Type</th>
              <th class="py-2 font-normal">State</th>
              <th class="py-2 font-normal text-right" title="OpenAI list price of the answers; replayed answers cost nothing">AI list price</th>
              <th class="py-2 font-normal text-right">Started</th>
            </tr>
          </thead>
          <tbody>
            @for (r of runs(); track r.id) {
              <tr class="border-b border-rule">
                <td class="py-2 pr-3 max-w-56 truncate">
                  <a [routerLink]="['/app/runs', r.id]" class="text-action hover:underline">{{ r.name }}</a>
                </td>
                <td class="py-2 pr-3">{{ r.document_type?.replaceAll('_', ' ') || '—' }}</td>
                <td class="py-2 pr-3">
                  <span [class]="stateClass(r.state)">{{ stateWord(r) }}</span>
                </td>
                <td class="py-2 text-right">{{ r.cost_usd ? '$' + r.cost_usd : '—' }}</td>
                <td class="py-2 text-right text-muted">{{ r.created_at | date: 'MMM d, HH:mm' }}</td>
              </tr>
            } @empty {
              <tr>
                <td colspan="5" class="py-6 text-muted">No runs yet. Run a sample or drop a file to start.</td>
              </tr>
            }
          </tbody>
        </table>
      </section>
    </div>
  `,
})
export class RunsPage implements OnDestroy {
  readonly api = inject(Api);
  private router = inject(Router);
  readonly samples = signal<Sample[]>([]);
  readonly runs = signal<RunRow[]>([]);
  readonly schemas = signal<SchemaInfo[]>([]);
  readonly dragging = signal(false);
  readonly busy = signal(false);
  readonly message = signal('');
  type: string | null = null;
  engines = 'vision';
  /** The list is checked again only while a run on it is still going, and not while the tab is hidden. */
  private timer = setInterval(() => {
    if (!document.hidden && this.runs().some((r) => r.state === 'queued' || r.state === 'running')) this.loadRuns();
  }, 4000);

  constructor() {
    this.api.samples().subscribe((s) => this.samples.set(s));
    this.api.schemas().subscribe((s) => this.schemas.set(s));
    this.loadRuns();
  }
  ngOnDestroy(): void {
    clearInterval(this.timer);
  }
  private loadRuns(): void {
    this.api.runs().subscribe((r) => this.runs.set(r));
  }
  stateWord(r: RunRow): string {
    if (r.state === 'queued' && r.attempts > 0) return `Retrying (${r.attempts} of 3)`;
    return { queued: 'Waiting', running: 'Reading', done: 'Done', failed: 'Failed' }[r.state];
  }
  stateClass(state: string): string {
    return state === 'failed' ? 'text-bad font-medium' : state === 'done' ? '' : 'text-doubt';
  }
  drop(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(false);
    const file = event.dataTransfer?.files[0];
    if (file) this.send(file);
  }
  picked(event: Event): void {
    const file = (event.target as HTMLInputElement).files?.[0];
    if (file) this.send(file);
  }
  private send(file: File): void {
    this.busy.set(true);
    this.message.set('');
    this.api.upload(file).subscribe({
      next: (f) =>
        this.api.startRun({ file_id: f.id, type: this.type, engines: this.engines, ocr: true }).subscribe({
          next: (run) => this.router.navigate(['/app/runs', run.id]),
          error: (e) => this.fail(e),
        }),
      error: (e) => this.fail(e),
    });
  }
  sample(s: Sample): void {
    this.busy.set(true);
    this.api.runSample(s.name).subscribe({
      next: (run) => this.router.navigate(['/app/runs', run.id]),
      error: (e) => this.fail(e),
    });
  }
  private fail(e: { status?: number; error?: { detail?: string } }): void {
    this.busy.set(false);
    this.message.set(
      e.status === 413
        ? 'That file is over 25 MB. Choose a smaller one.'
        : (e.error?.detail ?? 'The API did not answer. Check that the api container is running.'),
    );
  }
}
