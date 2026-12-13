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
    <header class="sticky top-0 z-20 border-b border-rule bg-white/85 backdrop-blur-md">
      <nav
        class="mx-auto flex h-16 max-w-6xl items-center gap-6 px-5 text-sm"
        aria-label="Sections"
      >
        <a
          href="#top"
          class="mr-auto flex items-center gap-2 font-display text-[1.05rem] font-semibold tracking-tight"
        >
          <span class="grid grid-cols-2 gap-[3px]" aria-hidden="true">
            <span class="size-[7px] rounded-[2px] bg-ok"></span>
            <span class="size-[7px] rounded-[2px] bg-doubt"></span>
            <span class="size-[7px] rounded-[2px] bg-none"></span>
            <span class="size-[7px] rounded-[2px] bg-bad"></span>
          </span>
          doc-parser</a
        >
        <div class="hidden gap-6 font-medium text-demo-muted md:flex">
          <a href="#watch" class="hover:text-demo-ink">Watch it read</a>
          <a href="#break" class="hover:text-demo-ink">Break it</a>
          <a href="#built" class="hover:text-demo-ink">How it's built</a>
          <a href="#proof" class="hover:text-demo-ink">Proof</a>
          <a href="#limits" class="hover:text-demo-ink">Limits</a>
        </div>
        <a [href]="github" class="font-medium text-demo-muted hover:text-demo-ink">GitHub</a>
        <a routerLink="/app" class="dp-btn dp-btn-primary dp-btn-sm">Open the app</a>
      </nav>
    </header>

    <main id="top" class="mx-auto max-w-6xl px-5">
      <!-- the claim and the three numbers -->
      <section
        class="flex flex-wrap items-end justify-between gap-x-12 gap-y-8 pt-14 pb-10 md:pt-20 md:pb-12"
      >
        <div class="max-w-2xl">
          <h1
            class="font-display text-[2.25rem] leading-[1.06] font-semibold tracking-[-0.03em] text-balance md:text-[3.25rem]"
          >
            A document parser that tells you which of its values to trust.
          </h1>
          <p class="dp-lead mt-5 max-w-xl md:text-[1.125rem]">
            Code reads the page first. AI fills only what code could not, and must quote the page
            for every value. A value turns green only when a check confirms it and that kind of
            evidence has measured right 99% of the time.
          </p>
        </div>
        <dl class="dp-card grid w-full grid-cols-3 sm:w-auto">
          @for (n of top; track n.key) {
            <div class="group relative border-l border-rule px-3 py-4 first:border-l-0 sm:px-5">
              <dt class="sr-only">{{ n.label }}</dt>
              <dd>
                <a
                  [href]="n.source"
                  class="block whitespace-nowrap font-display text-lg font-semibold tracking-tight tabular-nums hover:text-action sm:text-[1.6rem]"
                  [attr.aria-describedby]="'tip-' + n.key"
                  >{{ n.value }}</a
                >
                <span class="mt-0.5 block text-xs text-demo-muted">{{ n.label }}</span>
              </dd>
              <span
                [id]="'tip-' + n.key"
                role="tooltip"
                class="pointer-events-none absolute right-0 top-full z-10 mt-2 w-60 rounded-lg bg-demo-ink px-3 py-2 text-xs leading-snug text-white opacity-0 shadow-xl transition-opacity group-hover:opacity-100 group-focus-within:opacity-100"
                >{{ n.note }}</span
              >
            </div>
          }
        </dl>
      </section>

      <!-- the replay -->
      <section id="watch" aria-labelledby="watch-title" class="scroll-mt-20">
        <h2 id="watch-title" class="sr-only">Watch it read</h2>
        <div class="mb-4 flex flex-wrap gap-2" role="tablist" aria-label="Samples">
          @for (tab of tabs(); track tab.name) {
            <button
              type="button"
              role="tab"
              class="dp-chip"
              [attr.aria-selected]="current() === tab.name"
              (click)="current.set(tab.name)"
            >
              {{ tab.label }}
            </button>
          }
        </div>
        @if (sample(); as s) {
          <dp-replay [sample]="s" />
          <p class="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-demo-muted">
            <span>{{ s.note }}</span>
            @if (index(); as i) {
              <span
                >Recorded run, {{ i.exported_at | date: 'MMM d, y' }}, engine {{ i.engine }}</span
              >
            }
            <a routerLink="/app" class="dp-link font-medium">Run it live</a>
          </p>
        } @else {
          <div class="dp-band h-[30rem]" aria-busy="true"></div>
        }
      </section>

      <section id="break" aria-labelledby="break-title" class="scroll-mt-20 pt-20 md:pt-28">
        <h2 id="break-title" class="dp-h2">Try to break it</h2>
        <p class="dp-lead mt-3 mb-8 max-w-2xl">
          Four documents made to trip a parser. What the engine did is read from the saved runs.
        </p>
        <dp-break-it (see)="open($event.name, $event.label)" />
      </section>

      <section id="built" aria-labelledby="built-title" class="scroll-mt-20 pt-20 md:pt-28">
        <h2 id="built-title" class="dp-h2">How it's built</h2>
        <p class="dp-lead mt-3 mb-8 max-w-2xl">
          Code readers first, AI for the gaps, then a resolver that only lets through what it can
          check, and a colour that is earned by measurement.
        </p>
        <dp-built (see)="open($event.name, $event.label)" />
      </section>

      <section id="proof" aria-labelledby="proof-title" class="scroll-mt-20 pt-20 md:pt-28">
        <h2 id="proof-title" class="dp-h2">How we know</h2>
        <p class="dp-lead mt-3 mb-8 max-w-2xl">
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
