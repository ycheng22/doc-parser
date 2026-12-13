import { DecimalPipe } from '@angular/common';
import { Component, OnDestroy, computed, inject, input, signal, effect } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, Block, FieldResult, Run, RunEvent, SavedDocument, shown } from './api.service';
import { DocumentView } from './run-view/document-view';
import { FieldDetail } from './run-view/field-detail';
import { Box, RULE, TEXT, colourWord, evidenceBoxes, pathOf, reasonWord } from './run-view/words';

@Component({
  selector: 'app-run',
  imports: [RouterLink, FormsModule, DecimalPipe, DocumentView, FieldDetail],
  template: `
    @if (run(); as r) {
      <div class="flex flex-wrap items-baseline gap-x-6 gap-y-1">
        <a routerLink="/app" class="text-sm text-action hover:underline">Runs</a>
        <h1 class="text-2xl font-semibold tracking-tight">{{ r.file?.name }}</h1>
        <p class="text-muted text-sm">
          @if (r.result; as res) {
            {{ res.document_type.replaceAll('_', ' ') }}, {{ res.ms / 1000 | number: '1.1-1' }} s,
            <span
              title="What these AI answers cost at OpenAI's list price. Answers replayed from recordings cost nothing; real spend is in the ledger."
            >
              AI at list price \${{ res.cost_usd }}
            </span>
          }
        </p>
      </div>

      <!-- the steps of this run, as a bar in proportion to their time -->
      <div class="mt-4" aria-label="Steps of this run">
        <div class="flex h-7 w-full overflow-hidden rounded border border-rule bg-sheet text-xs">
          @for (seg of segments(); track seg.step) {
            <div
              class="flex items-center px-2 whitespace-nowrap border-r border-rule last:border-r-0"
              [class.text-muted]="seg.kind === 'skipped'"
              [class.bg-paper]="seg.kind === 'started'"
              [class.text-bad]="seg.kind === 'failed'"
              [style.flex-grow]="seg.weight"
              [title]="seg.title"
            >
              {{ seg.label }}
            </div>
          }
        </div>
        @if (r.state === 'queued' || r.state === 'running') {
          <p class="mt-2 text-sm text-doubt" role="status">
            {{
              r.state === 'queued'
                ? r.attempts
                  ? 'Waiting to retry'
                  : 'Waiting for the worker'
                : 'Reading'
            }}…
          </p>
        }
        @if (r.state === 'failed') {
          <p class="mt-2 text-sm text-bad" role="alert">
            This run failed 3 times ({{ r.error_code }}).
            <button type="button" class="underline" (click)="retry()">Try again</button>
          </p>
        }
        @if (r.result?.error; as err) {
          <p class="mt-2 text-sm text-bad" role="alert">{{ err }}</p>
        }
        @if (r.result?.warnings?.length) {
          <p class="mt-2 text-sm text-muted">Notes: {{ r.result!.warnings.join('; ') }}</p>
        }
      </div>

      <div class="mt-6 grid gap-8 lg:grid-cols-[minmax(0,6fr)_minmax(0,5fr)]">
        <!-- the document, with the selected field's evidence marked -->
        <section
          aria-label="Document"
          class="lg:sticky lg:top-4 self-start max-h-[calc(100vh-2rem)] overflow-auto"
        >
          <dp-document
            [doc]="doc()"
            [pageSrc]="pageSrc"
            [boxes]="boxes()"
            [marked]="marked()"
            [colour]="current()?.color ?? null"
          />
        </section>

        <!-- the fields -->
        <section aria-label="Values">
          @if (r.result; as res) {
            <ul class="border-t border-rule">
              @for (f of fields(); track f.field) {
                <li class="border-b border-rule">
                  <button
                    type="button"
                    class="group flex w-full gap-3 py-3 text-left"
                    [attr.aria-expanded]="selected() === f.field"
                    (click)="select(f.field)"
                  >
                    <span class="w-1.5 shrink-0 rounded-full" [class]="rule(f)"></span>
                    <span class="min-w-0 flex-1">
                      <span class="flex flex-wrap items-baseline gap-x-3">
                        <span class="text-sm text-muted">{{ label(f) }}</span>
                        <span class="ml-auto text-sm font-medium" [class]="text(f)">{{
                          colourWord(f)
                        }}</span>
                      </span>
                      <span class="block text-lg font-medium break-words">{{ value(f) }}</span>
                      <span
                        class="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted"
                      >
                        @if (f.confidence) {
                          <span
                            >at least {{ f.confidence.rate * 100 | number: '1.0-1' }}% right, on
                            {{ f.confidence.support }} measured values</span
                          >
                        } @else if (f.reason) {
                          <span>{{ reason(f) }}</span>
                        }
                      </span>
                      <!-- the path: always the same steps, skipped ones dimmed -->
                      <span class="mt-2 flex flex-wrap gap-1" aria-label="Path">
                        @for (s of path(f); track s.step) {
                          <span
                            class="rounded-sm border px-1.5 py-0.5 text-[11px] leading-none"
                            [class]="
                              s.status === 'used'
                                ? 'border-ink text-ink'
                                : s.status === 'failed'
                                  ? 'border-bad text-bad'
                                  : 'border-rule text-muted/60 border-dashed'
                            "
                            [title]="s.detail || s.status"
                            >{{ s.word }}</span
                          >
                        }
                      </span>
                    </span>
                  </button>
                  @if (selected() === f.field) {
                    <div class="pb-4 pl-4.5 text-sm">
                      <dp-field-detail [field]="f" [blocks]="blockById()" />
                    </div>
                  }
                </li>
              }
            </ul>

            <form class="mt-6" (ngSubmit)="ask()">
              <label class="block font-medium" for="question"
                >Ask your own question about this document</label
              >
              <p class="text-sm text-muted">
                Answered by text AI from quoted lines, and never shown green.
              </p>
              <div class="mt-2 flex flex-wrap gap-2">
                <input
                  id="question"
                  name="question"
                  [(ngModel)]="question"
                  maxlength="300"
                  class="min-w-0 flex-1 rounded border border-rule bg-sheet px-3 py-2"
                  placeholder="Is there a late fee?"
                />
                <select
                  name="as"
                  [(ngModel)]="answerAs"
                  class="rounded border border-rule bg-sheet px-2"
                  aria-label="Answer type"
                >
                  <option value="auto">Any answer</option>
                  <option value="yes_no">Yes or no</option>
                  <option value="date">A date</option>
                  <option value="money">An amount</option>
                  <option value="number">A number</option>
                  <option value="text">Text</option>
                </select>
                <button
                  type="submit"
                  class="rounded bg-action px-4 py-2 font-medium text-white disabled:opacity-50"
                  [disabled]="!question.trim() || r.state !== 'done'"
                >
                  Ask
                </button>
              </div>
              @if (askError()) {
                <p class="mt-2 text-sm text-bad" role="alert">{{ askError() }}</p>
              }
            </form>
          }
        </section>
      </div>
    } @else if (missing()) {
      <p>
        No run with this id. <a routerLink="/app" class="text-action underline">Back to runs</a>
      </p>
    }
  `,
})
export class RunPage implements OnDestroy {
  readonly api = inject(Api);
  private router = inject(Router);
  readonly id = input.required<string>();
  readonly run = signal<(Run & { file?: { name: string } }) | null>(null);
  readonly doc = signal<SavedDocument | null>(null);
  readonly missing = signal(false);
  readonly selected = signal<string | null>(null);
  readonly askError = signal('');
  question = '';
  answerAs = 'auto';
  private stream: EventSource | null = null;
  private timer?: ReturnType<typeof setTimeout>;

  constructor() {
    effect(() => this.load(this.id()));
  }

  readonly fields = computed(() => Object.values(this.run()?.result?.fields ?? {}));
  readonly blockById = computed(
    () => new Map((this.doc()?.blocks ?? []).map((b) => [b.id, b] as [string, Block])),
  );
  readonly current = computed(() => this.fields().find((f) => f.field === this.selected()) ?? null);
  readonly marked = computed(
    () => new Set((this.current()?.evidence ?? []).flatMap((e) => e.block_ids)),
  );
  readonly boxes = computed<Box[]>(() => evidenceBoxes(this.current(), this.blockById()));
  readonly pageSrc = (page: number) => this.api.pageUrl(this.run()?.file_id ?? '', page);
  readonly segments = computed(() => {
    const events = this.run()?.events ?? [];
    const steps = new Map<string, RunEvent>();
    for (const e of events) if (e.step !== 'run') steps.set(e.step, e);
    return ['read', 'extract'].map((step) => {
      const e = steps.get(step);
      const kind = e?.kind ?? 'waiting';
      const secs = e && e.kind === 'finished' ? `${(e.ms / 1000).toFixed(1)} s` : '';
      const label =
        step === 'read'
          ? kind === 'skipped'
            ? 'Read: saved copy'
            : `Read the file ${secs}`
          : `Extract ${secs}${e && e.ai_calls ? `, ${e.ai_calls} AI answers, $${Number(e.cost_usd).toFixed(4)} list price` : ''}`;
      return {
        step,
        kind,
        label: kind === 'waiting' ? `${step === 'read' ? 'Read' : 'Extract'}: waiting` : label,
        weight: Math.max(1, e?.ms ?? 0),
        title: e?.code ?? '',
      };
    });
  });

  private load(id: string): void {
    this.stream?.close();
    clearTimeout(this.timer);
    this.api.run(id).subscribe({
      next: (r) => {
        this.run.set(r);
        this.loadDocument(r);
        if (r.state === 'queued' || r.state === 'running') this.follow(id);
      },
      error: () => this.missing.set(true),
    });
  }
  private loadDocument(r: Run): void {
    if (this.doc() || r.events.every((e) => e.step !== 'read' || e.kind === 'started')) return;
    this.api.document(r.id).subscribe({ next: (d) => this.doc.set(d), error: () => {} });
  }
  private follow(id: string): void {
    const source = new EventSource(this.api.eventsUrl(id));
    this.stream = source;
    source.onmessage = (m) => {
      const e = JSON.parse(m.data) as RunEvent;
      this.run.update((r) =>
        r ? { ...r, state: 'running', events: [...r.events.filter((x) => x.id !== e.id), e] } : r,
      );
      if (e.step === 'read' && e.kind !== 'started') this.loadDocument(this.run()!);
    };
    source.addEventListener('end', () => {
      source.close();
      this.api.run(id).subscribe((r) => {
        this.run.set(r);
        this.loadDocument(r);
      });
    });
    source.onerror = () => {
      source.close();
      this.poll(id);
    };
  }
  /** The live connection dropped: check the run every 2 s until it ends (not while the tab is hidden). */
  private poll(id: string): void {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => {
      if (document.hidden) return this.poll(id);
      this.api.run(id).subscribe({
        next: (r) => {
          if (id !== this.id()) return;
          this.run.set(r);
          this.loadDocument(r);
          if (r.state === 'queued' || r.state === 'running') this.poll(id);
        },
        error: () => this.poll(id),
      });
    }, 2000);
  }
  ngOnDestroy(): void {
    this.stream?.close();
    clearTimeout(this.timer);
  }

  select(name: string): void {
    this.selected.set(this.selected() === name ? null : name);
  }
  rule(f: FieldResult): string {
    return RULE[f.color ?? 'grey'];
  }
  text(f: FieldResult): string {
    return TEXT[f.color ?? 'grey'];
  }
  colourWord(f: FieldResult): string {
    return colourWord(f.color);
  }
  reason(f: FieldResult): string {
    return reasonWord(f.reason);
  }
  label(f: FieldResult): string {
    const q = this.run()?.questions.find((x) => `q${x.position}` === f.field);
    return q ? q.text : f.field.replaceAll('_', ' ');
  }
  value(f: FieldResult): string {
    return shown(f.value);
  }
  path(f: FieldResult) {
    return pathOf(f);
  }
  ask(): void {
    const r = this.run();
    if (!r || !this.question.trim()) return;
    this.askError.set('');
    this.api.ask(r.id, [{ text: this.question.trim(), as: this.answerAs }]).subscribe({
      next: (next) => {
        this.question = '';
        this.router.navigate(['/app/runs', next.id]);
      },
      error: (e) => this.askError.set(e.error?.detail ?? 'The question could not be sent.'),
    });
  }
  retry(): void {
    const r = this.run();
    if (r) this.api.retry(r.id).subscribe(() => this.load(r.id));
  }
}
