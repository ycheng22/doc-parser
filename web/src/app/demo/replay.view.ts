import {
  Component,
  ElementRef,
  OnDestroy,
  afterNextRender,
  computed,
  effect,
  inject,
  input,
  signal,
  untracked,
} from '@angular/core';
import { FieldResult, shown } from '../api.service';
import { DocumentView } from '../run-view/document-view';
import { FieldDetail } from '../run-view/field-detail';
import { BOX, Box, evidenceBoxes, stepWord } from '../run-view/words';
import { DemoSample } from './demo-data';
import { noteFor } from './notes';
import { appearances, colouredAt, currentStation, replayMs, stationOf, timeline } from './replay';

const DOT: Record<string, string> = {
  green: 'bg-ok',
  yellow: 'bg-doubt',
  red: 'bg-bad',
  grey: 'bg-none',
};
const NEUTRAL_BOX = 'border-station-text bg-station-text/10';

/** A saved run replayed step by step: the engine's stations light up, values arrive with their margin notes. */
@Component({
  selector: 'dp-replay',
  imports: [DocumentView, FieldDetail],
  host: { class: 'block' },
  template: `
    <div class="dp-band p-4 md:p-6">
      <!-- the engine's stations -->
      <ol
        class="flex gap-1.5 overflow-x-auto pb-1 [scrollbar-width:none]"
        aria-label="The engine's steps"
      >
        @for (b of beats(); track b.station) {
          <li
            class="min-w-[4.5rem] flex-1 rounded-lg px-2 py-2 text-center font-plex-cond text-[11.5px] font-medium tracking-wide whitespace-nowrap transition-colors duration-300"
            [class]="stationClass(b.station, b.used)"
            [title]="b.used ? '' : 'Skipped on this run' + (b.why ? ': ' + b.why : '')"
            [attr.aria-current]="current() === b.station ? 'step' : null"
          >
            {{ word(b.station) }}
          </li>
        }
      </ol>

      <!-- controls -->
      <div class="mt-4 flex items-center gap-2 text-band-muted">
        <button type="button" class="ctl" (click)="restart()" aria-label="Restart the replay">
          ↺
        </button>
        <button type="button" class="ctl" (click)="step(-1)" aria-label="Back one step">‹</button>
        <button
          type="button"
          class="ctl w-9"
          (click)="toggle()"
          [attr.aria-label]="playing() ? 'Pause the replay' : 'Play the replay'"
        >
          {{ playing() ? '❚❚' : '▶' }}
        </button>
        <button type="button" class="ctl" (click)="step(1)" aria-label="Forward one step">›</button>
        <div class="ml-2 h-1.5 flex-1 rounded-full bg-station" aria-hidden="true">
          <div
            class="h-1.5 rounded-full bg-station-lit"
            [style.width.%]="(t() / total()) * 100"
          ></div>
        </div>
      </div>

      <div class="mt-5 grid gap-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div class="max-h-[34rem] overflow-auto rounded-xl bg-white text-ink ring-1 ring-white/10">
          <dp-document
            [doc]="sample().doc"
            [pageSrc]="sample().pageSrc"
            [boxes]="boxes()"
            [marked]="marked()"
            [colour]="null"
            empty="This sample has no page to show."
          />
        </div>

        <!-- the values, in the order they arrived -->
        <ul class="text-sm" aria-label="Values read so far">
          @for (f of shown(); track f.field) {
            <li class="border-b border-band-line">
              <button
                type="button"
                class="grid w-full grid-cols-[0.75rem_minmax(0,1fr)_auto] items-baseline gap-x-2.5 rounded-md px-1 py-2.5 text-left hover:bg-white/[0.03]"
                [attr.aria-expanded]="pinned() === f.field"
                (click)="pin(f.field)"
              >
                <span
                  class="h-2.5 w-2.5 rounded-full transition-colors duration-500"
                  [class]="coloured() ? dot(f) : 'bg-station-text'"
                ></span>
                <span class="min-w-0">
                  <span class="block text-xs text-band-muted">{{ label(f) }}</span>
                  <span class="block font-medium tabular-nums break-words">{{ value(f) }}</span>
                </span>
                <span
                  class="font-plex-cond text-[11px] tracking-wide text-band-muted whitespace-nowrap"
                  >{{ word(station(f)) }}</span
                >
              </button>
              @if (noteField() === f.field) {
                @let n = note(f);
                <p class="pb-3 pl-5 font-note text-[15px] leading-snug text-band-text">
                  <span class="font-semibold">{{ n.lead }}.</span> {{ n.body }}
                  @if (coloured()) {
                    <span class="italic text-band-muted"> {{ n.tail }}</span>
                  }
                </p>
              }
              @if (pinned() === f.field) {
                <div class="mb-3 ml-5 rounded-lg bg-white p-3.5 text-ink">
                  <dp-field-detail [field]="f" [blocks]="sample().blocks" />
                </div>
              }
            </li>
          } @empty {
            <li class="py-2 text-band-muted">Values appear here as the engine reads them.</li>
          }
        </ul>
      </div>
    </div>
  `,
  styles: `
    .ctl {
      display: inline-grid;
      place-items: center;
      height: 2rem;
      min-width: 2rem;
      border-radius: 0.5rem;
      background: var(--color-station);
      color: var(--color-station-lit);
    }
    .ctl:hover {
      background: var(--color-band-line);
    }
  `,
})
export class ReplayView implements OnDestroy {
  readonly sample = input.required<DemoSample>();
  readonly autoplay = input(true);

  private host = inject(ElementRef<HTMLElement>);
  readonly t = signal(0);
  readonly playing = signal(false);
  readonly pinned = signal<string | null>(null);
  private inView = false;
  private played = new Set<string>();
  private frame = 0;
  private observer?: IntersectionObserver;
  private readonly reduced =
    typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches;
  private readonly onHidden = () => document.hidden && this.pause();

  readonly result = computed(() => this.sample().run.result!);
  readonly beats = computed(() => timeline(this.result()));
  readonly total = computed(() => replayMs(this.beats()));
  readonly arrive = computed(() => appearances(this.result(), this.beats()));
  readonly current = computed(() => currentStation(this.t(), this.beats()));
  readonly coloured = computed(() => colouredAt(this.t(), this.beats()));
  readonly shown = computed(() => {
    const at = this.arrive();
    return Object.values(this.result().fields)
      .filter((f) => (at.get(f.field) ?? 0) <= this.t())
      .sort((a, b) => (at.get(a.field) ?? 0) - (at.get(b.field) ?? 0));
  });
  /** The note on screen: the pinned value's, else the one that arrived last. */
  readonly noteField = computed(() => this.pinned() ?? this.shown().at(-1)?.field ?? null);
  readonly boxes = computed<(Box & { cls: string })[]>(() =>
    this.shown().flatMap((f) =>
      evidenceBoxes(f, this.sample().blocks).map((b) => ({
        ...b,
        cls:
          (this.coloured() ? BOX[f.color ?? 'grey'] : NEUTRAL_BOX) +
          (this.noteField() === f.field ? ' ring-2 ring-offset-1 ring-band' : ''),
      })),
    ),
  );
  readonly marked = computed(() => {
    const f = this.shown().find((x) => x.field === this.noteField());
    return new Set((f?.evidence ?? []).flatMap((e) => e.block_ids));
  });

  constructor() {
    // a new sample starts from the beginning, or at the end when motion is reduced
    effect(() => {
      const name = this.sample().name;
      untracked(() => {
        this.pause();
        this.pinned.set(null);
        this.t.set(this.reduced ? this.total() : 0);
        if (this.inView && this.autoplay() && !this.reduced) this.play(name);
      });
    });
    afterNextRender(() => {
      this.observer = new IntersectionObserver(
        ([entry]) => {
          this.inView = entry.isIntersecting;
          const name = this.sample().name;
          if (this.inView && this.autoplay() && !this.reduced && !this.played.has(name))
            this.play(name);
          if (!this.inView) this.pause();
        },
        { threshold: 0.3 },
      );
      this.observer.observe(this.host.nativeElement);
      document.addEventListener('visibilitychange', this.onHidden);
    });
  }

  ngOnDestroy(): void {
    this.pause();
    this.observer?.disconnect();
    document.removeEventListener('visibilitychange', this.onHidden);
  }

  private play(name = this.sample().name): void {
    this.played.add(name);
    if (this.t() >= this.total()) this.t.set(0);
    this.playing.set(true);
    // time comes from the clock, not from frames: a throttled tab plays at the same speed, only less smoothly
    const startedAt = performance.now();
    const from = this.t();
    cancelAnimationFrame(this.frame);
    const tick = (now: number) => {
      const next = Math.min(this.total(), from + (now - startedAt));
      this.t.set(next);
      if (next >= this.total()) this.playing.set(false);
      else this.frame = requestAnimationFrame(tick);
    };
    this.frame = requestAnimationFrame(tick);
  }
  private pause(): void {
    cancelAnimationFrame(this.frame);
    this.playing.set(false);
  }

  toggle(): void {
    if (this.playing()) this.pause();
    else this.play();
  }
  restart(): void {
    this.pinned.set(null);
    this.t.set(0);
    this.play();
  }
  /** Jump to the start of the next or previous station that did something. */
  step(by: 1 | -1): void {
    this.pause();
    const used = this.beats().filter((b) => b.used);
    const now = this.t();
    if (by > 0) {
      const next = used.find((b) => b.at > now);
      this.t.set(next ? next.at : this.total());
    } else {
      const back = used.filter((b) => b.at < now - 1).at(-1);
      this.t.set(back ? back.at : 0);
    }
  }
  pin(field: string): void {
    this.pause();
    this.pinned.set(this.pinned() === field ? null : field);
  }

  stationClass(station: string, used: boolean): string {
    if (!used) return 'bg-station/40 text-station-text/60 line-through';
    const beat = this.beats().find((b) => b.station === station)!;
    if (this.t() < beat.at) return 'bg-station text-station-text';
    return this.current() === station
      ? 'bg-station-lit text-band ring-2 ring-station-lit/50'
      : 'bg-station-lit text-band';
  }
  word(station: string): string {
    return station === 'colour' ? 'Colour' : stepWord(station);
  }
  station(f: FieldResult): string {
    return stationOf(f);
  }
  label(f: FieldResult): string {
    const q = this.sample().run.questions.find((x) => `q${x.position}` === f.field);
    return q ? q.text : f.field.replaceAll('_', ' ');
  }
  value(f: FieldResult): string {
    const n = Number(f.value);
    if (f.type === 'money' && typeof f.value === 'string' && f.value !== '' && !isNaN(n))
      return n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    return shown(f.value);
  }
  dot(f: FieldResult): string {
    return DOT[f.color ?? 'grey'];
  }
  note(f: FieldResult) {
    return noteFor(f, this.sample().blocks, this.label(f));
  }
}
