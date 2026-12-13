import { DatePipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { toObservable, toSignal } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';
import { switchMap } from 'rxjs';
import { BreakItView } from './break-it.view';
import { BuiltView } from './built.view';
import { ClosingView } from './closing.view';
import { DemoData } from './demo-data';
import { GITHUB } from './links';
import { TOP } from './numbers';
import { ProofView } from './proof.view';
import { ReplayView } from './replay.view';

/** The tabs over the replay; the scanned pay stub opens the page. */
const TABS = [
  { name: 'pay-stub-scan', label: 'Scanned pay stub' },
  { name: 'pay-stub', label: 'Pay stub' },
  { name: 'receipt-photo', label: 'Receipt photo' },
  { name: 'bank-statement-injection', label: 'Bank statement' },
];

/** The demo page: what doc-parser does, shown on saved runs. It never calls the API. */
@Component({
  selector: 'dp-demo',
  imports: [RouterLink, ReplayView, DatePipe, BreakItView, BuiltView, ProofView, ClosingView],
  host: { class: 'block min-h-screen bg-demo-page text-demo-ink font-plex' },
  template: `
    <header class="sticky top-0 z-20 border-b border-rule/70 bg-demo-page/90 backdrop-blur">
      <nav
        class="mx-auto flex h-14 max-w-6xl items-center gap-6 px-5 text-sm"
        aria-label="Sections"
      >
        <a href="#top" class="mr-auto text-base font-semibold tracking-tight">doc-parser</a>
        <div class="hidden gap-5 text-demo-muted md:flex">
          <a href="#watch" class="hover:text-demo-ink">Watch it read</a>
          <a href="#break" class="hover:text-demo-ink">Break it</a>
          <a href="#built" class="hover:text-demo-ink">How it's built</a>
          <a href="#proof" class="hover:text-demo-ink">Proof</a>
          <a href="#limits" class="hover:text-demo-ink">Limits</a>
        </div>
        <a [href]="github" class="text-demo-muted hover:text-demo-ink">GitHub</a>
        <a
          routerLink="/app"
          class="rounded-md bg-band px-3 py-1.5 font-medium text-station-lit hover:bg-band-line"
          >Open the app</a
        >
      </nav>
    </header>

    <main id="top" class="mx-auto max-w-6xl px-5">
      <!-- the claim and the three numbers -->
      <section
        class="flex flex-wrap items-end justify-between gap-x-10 gap-y-6 pt-10 pb-7 md:pt-14"
      >
        <div class="max-w-xl">
          <h1 class="text-[2rem] leading-[1.12] font-semibold tracking-[-0.01em] md:text-[2.6rem]">
            A document parser that tells you which of its values to trust.
          </h1>
          <p class="mt-4 text-[1.05rem] leading-relaxed text-demo-muted">
            Code reads the page first. AI fills only what code could not, and must quote the page
            for every value. A value turns green only when a check confirms it and that kind of
            evidence has measured right 99% of the time.
          </p>
        </div>
        <dl class="grid w-full grid-cols-3 rounded-lg border border-rule bg-white sm:w-auto">
          @for (n of top; track n.key) {
            <div class="group relative border-l border-rule px-3 py-3 first:border-l-0 sm:px-4">
              <dt class="sr-only">{{ n.label }}</dt>
              <dd>
                <a
                  [href]="n.source"
                  class="block whitespace-nowrap text-base font-semibold sm:text-[1.35rem] tabular-nums hover:underline"
                  [attr.aria-describedby]="'tip-' + n.key"
                  >{{ n.value }}</a
                >
                <span class="block text-xs text-demo-muted">{{ n.label }}</span>
              </dd>
              <span
                [id]="'tip-' + n.key"
                role="tooltip"
                class="pointer-events-none absolute right-0 top-full z-10 mt-2 w-60 rounded-md bg-demo-ink px-3 py-2 text-xs leading-snug text-white opacity-0 shadow-lg transition-opacity group-hover:opacity-100 group-focus-within:opacity-100"
                >{{ n.note }}</span
              >
            </div>
          }
        </dl>
      </section>

      <!-- the replay -->
      <section id="watch" aria-labelledby="watch-title" class="scroll-mt-16">
        <h2 id="watch-title" class="sr-only">Watch it read</h2>
        <div class="mb-3 flex flex-wrap gap-2" role="tablist" aria-label="Samples">
          @for (tab of tabs(); track tab.name) {
            <button
              type="button"
              role="tab"
              class="rounded-full border px-3.5 py-1.5 text-sm"
              [class]="
                current() === tab.name
                  ? 'border-band bg-band text-station-lit'
                  : 'border-rule bg-white text-demo-muted hover:text-demo-ink'
              "
              [attr.aria-selected]="current() === tab.name"
              (click)="current.set(tab.name)"
            >
              {{ tab.label }}
            </button>
          }
        </div>
        @if (sample(); as s) {
          <dp-replay [sample]="s" />
          <p class="mt-2 flex flex-wrap gap-x-4 text-xs text-demo-muted">
            <span>{{ s.note }}</span>
            @if (index(); as i) {
              <span
                >Recorded run, {{ i.exported_at | date: 'MMM d, y' }}, engine {{ i.engine }}</span
              >
            }
            <a routerLink="/app" class="text-action hover:underline">Run it live</a>
          </p>
        } @else {
          <div class="h-[30rem] rounded-xl bg-band" aria-busy="true"></div>
        }
      </section>

      <section id="break" aria-labelledby="break-title" class="scroll-mt-16 pt-16">
        <h2 id="break-title" class="text-2xl font-semibold tracking-tight">Try to break it</h2>
        <p class="mt-2 mb-5 max-w-2xl text-[1.02rem] leading-relaxed text-demo-muted">
          Four documents made to trip a parser. What the engine did is read from the saved runs.
        </p>
        <dp-break-it (see)="open($event.name, $event.label)" />
      </section>

      <section id="built" aria-labelledby="built-title" class="scroll-mt-16 pt-16">
        <h2 id="built-title" class="text-2xl font-semibold tracking-tight">How it's built</h2>
        <p class="mt-2 mb-5 max-w-2xl text-[1.02rem] leading-relaxed text-demo-muted">
          Code readers first, AI for the gaps, then a resolver that only lets through what it can
          check, and a colour that is earned by measurement.
        </p>
        <dp-built (see)="open($event.name, $event.label)" />
      </section>

      <section id="proof" aria-labelledby="proof-title" class="scroll-mt-16 pt-16">
        <h2 id="proof-title" class="text-2xl font-semibold tracking-tight">How we know</h2>
        <p class="mt-2 mb-6 max-w-2xl text-[1.02rem] leading-relaxed text-demo-muted">
          Frozen test sets the engine was never tuned on. Each number says which phase it is from
          and links to the results file.
        </p>
        <dp-proof />
      </section>

      <dp-closing />
    </main>
  `,
})
export class DemoPage {
  private data = inject(DemoData);
  readonly github = GITHUB;
  readonly top = [
    { key: 'greenWrong', label: 'green values wrong', ...TOP.greenWrong },
    { key: 'accuracy', label: 'accuracy, 3 test sets', ...TOP.accuracy },
    { key: 'aiCost', label: 'AI cost per document', ...TOP.aiCost },
  ];
  /** Samples a "break it" card opened are added after the four standing tabs. */
  readonly extra = signal<{ name: string; label: string }[]>([]);
  readonly tabs = computed(() => [...TABS, ...this.extra()]);
  readonly current = signal(TABS[0].name);
  readonly index = toSignal(this.data.index());
  readonly sample = toSignal(
    toObservable(this.current).pipe(switchMap((name) => this.data.sample(name))),
  );

  /** Show a sample in the replay (from a "break it" card) and scroll to it. */
  open(name: string, label: string): void {
    if (!this.tabs().some((t) => t.name === name))
      this.extra.update((x) => [...x, { name, label }]);
    this.current.set(name);
    document.getElementById('watch')?.scrollIntoView({ behavior: 'smooth' });
  }
}
