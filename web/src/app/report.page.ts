import { DecimalPipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { Api, Report } from './api.service';

@Component({
  selector: 'app-report',
  imports: [DecimalPipe],
  template: `
    <h1 class="text-2xl font-semibold tracking-tight">How accurate it is</h1>
    <p class="mt-2 max-w-prose text-muted">
      A value is green only when a check confirms it and values with the same kind of evidence were measured right at
      least 99% of the time on the calibration set (the exact one-sided 95% lower bound, on at least 30 examples), so a
      wrong green should be rare.
    </p>

    <div class="mt-8 grid gap-10 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      <section aria-labelledby="rates">
        <h2 id="rates" class="text-lg font-semibold">Measured evidence patterns</h2>
        @if (report()?.rates; as rates) {
          <p class="text-sm text-muted">{{ rates.levels }} pattern levels from {{ rates.runs.length }} calibration runs.</p>
          <table class="mt-3 w-full text-sm">
            <thead class="text-left text-muted">
              <tr class="border-b border-rule">
                <th class="py-2 font-normal">Evidence pattern</th>
                <th class="py-2 font-normal text-right">Right</th>
                <th class="py-2 font-normal text-right">Share</th>
              </tr>
            </thead>
            <tbody>
              @for (p of top(); track p.level) {
                <tr class="border-b border-rule">
                  <td class="py-1.5 pr-3 break-all">{{ p.level.replaceAll('|', ', ') }}</td>
                  <td class="py-1.5 text-right whitespace-nowrap">{{ p.right }} of {{ p.total }}</td>
                  <td class="py-1.5 text-right">{{ (p.right / p.total) * 100 | number: '1.0-1' }}%</td>
                </tr>
              }
            </tbody>
          </table>
        } @else {
          <p class="mt-3 text-sm text-muted">No rates file (config/rates.json), so no value is green.</p>
        }
      </section>

      <section aria-labelledby="published">
        <h2 id="published" class="text-lg font-semibold">Published results</h2>
        <div class="mt-3 flex flex-wrap gap-2">
          @for (name of report()?.results ?? []; track name) {
            <button
              type="button"
              class="rounded border px-2 py-1 text-sm"
              [class]="name === open() ? 'border-ink' : 'border-rule text-muted'"
              (click)="show(name)"
            >
              {{ name.replace('.md', '').replaceAll('-', ' ') }}
            </button>
          }
        </div>
        @if (doc()) {
          <pre class="mt-4 max-h-[70vh] overflow-auto whitespace-pre-wrap border border-rule bg-sheet p-4 text-sm leading-relaxed font-sans">{{ doc() }}</pre>
        }
      </section>
    </div>
  `,
})
export class ReportPage {
  private api = inject(Api);
  readonly report = signal<Report | null>(null);
  readonly doc = signal('');
  readonly open = signal('');
  readonly top = computed(() =>
    [...(this.report()?.rates?.patterns ?? [])].sort((a, b) => b.total - a.total).slice(0, 40),
  );

  constructor() {
    this.api.report().subscribe((r) => {
      this.report.set(r);
      const last = r.results.at(-1);
      if (last) this.show(last);
    });
  }
  show(name: string): void {
    this.open.set(name);
    this.api.resultDoc(name).subscribe((t) => this.doc.set(t));
  }
}
