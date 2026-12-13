import { Component } from '@angular/core';
import {
  BASELINE,
  FALSE_GREENS,
  GREEN_RULE,
  LAYERS,
  MODELS_COMPARED,
  PHASE5TO8,
  SETS,
} from './numbers';

/** Series colours, in the fixed categorical order (validated: CVD and normal-vision separation pass). */
const SERIES = ['#257de0', '#f47230', '#00b894'];
const NAMES: Record<string, string> = { plain: 'Generated', hard: 'Hard', types: 'Breadth' };

// layer chart geometry
const W = 960;
const H = 300;
const L = 48;
const R = 24;
const T = 16;
const B = 40;
const STEPS = [...LAYERS.steps, 'Phase 8'];
const x = (i: number) => L + (i * (W - L - R)) / (STEPS.length - 1);
const y = (v: number) => T + ((100 - v) * (H - T - B)) / 100;

/** How we know: the layer chart, the baseline, phase 5 to phase 8, the green rule, and the two AI providers. */
@Component({
  selector: 'dp-proof',
  template: `
    <div class="grid grid-cols-1 gap-10 lg:grid-cols-2">
      <!-- layers -->
      <figure class="lg:col-span-2">
        <figcaption class="mb-3">
          <h3 class="text-lg font-semibold">
            Accuracy as each layer is added, on the three test sets
          </h3>
          <p class="mt-1 text-sm text-demo-muted">
            Layers measured in
            <a [href]="layers.source" class="text-action hover:underline">phase 5</a>; the last
            point is <a [href]="p58.source" class="text-action hover:underline">phase 8</a>, after
            the fixes. Text AI is the big step: it reads what rules and OCR could not.
          </p>
        </figcaption>
        <div class="rounded-lg border border-rule bg-white p-3 md:p-5">
          <ul class="mb-2 flex flex-wrap gap-x-5 gap-y-1 text-sm">
            @for (s of series; track s.key) {
              <li class="flex items-center gap-2">
                <span class="inline-block h-0.5 w-5 rounded" [style.background]="s.colour"></span>
                {{ s.name }}
                <span class="tabular-nums text-demo-muted">{{ pct(s.last) }} in phase 8</span>
              </li>
            }
          </ul>
          <div class="overflow-x-auto" tabindex="0" aria-label="Layer chart">
            <svg
              [attr.viewBox]="'0 0 ' + w + ' ' + h"
              class="block h-auto w-full min-w-[600px]"
              role="img"
              aria-labelledby="layers-desc"
            >
              <desc id="layers-desc">
                Accuracy rises from 4 to 22% with native text alone to about 84% once text AI is
                added, and to 85 to 93% in phase 8.
              </desc>
              @for (g of grid; track g) {
                <line
                  [attr.x1]="l"
                  [attr.x2]="w - r"
                  [attr.y1]="y(g)"
                  [attr.y2]="y(g)"
                  stroke="#e4e9ee"
                />
                <text
                  [attr.x]="l - 8"
                  [attr.y]="y(g) + 4"
                  text-anchor="end"
                  class="fill-demo-muted text-[13px]"
                >
                  {{ g }}%
                </text>
              }
              @for (s of steps; track s; let i = $index) {
                <text
                  [attr.x]="x(i)"
                  [attr.y]="h - 14"
                  text-anchor="middle"
                  class="text-[13px]"
                  [class]="
                    i === steps.length - 1 ? 'fill-demo-ink font-semibold' : 'fill-demo-muted'
                  "
                >
                  {{ s }}
                </text>
              }
              <line
                [attr.x1]="(x(steps.length - 2) + x(steps.length - 1)) / 2"
                [attr.x2]="(x(steps.length - 2) + x(steps.length - 1)) / 2"
                [attr.y1]="t"
                [attr.y2]="h - b"
                stroke="#c9d3dd"
                stroke-dasharray="3 3"
              />
              @for (s of series; track s.key) {
                <polyline
                  [attr.points]="s.points"
                  fill="none"
                  [attr.stroke]="s.colour"
                  stroke-width="2"
                  stroke-linejoin="round"
                  stroke-linecap="round"
                />
                <line
                  [attr.x1]="s.lastLayer.x"
                  [attr.y1]="s.lastLayer.y"
                  [attr.x2]="s.p8.x"
                  [attr.y2]="s.p8.y"
                  [attr.stroke]="s.colour"
                  stroke-width="2"
                  stroke-dasharray="4 4"
                />
                @for (p of s.dots; track $index) {
                  <circle
                    [attr.cx]="p.x"
                    [attr.cy]="p.y"
                    r="4"
                    [attr.fill]="s.colour"
                    stroke="#fff"
                    stroke-width="2"
                  >
                    <title>{{ s.name }}, {{ p.step }}: {{ pct(p.v) }}</title>
                  </circle>
                }
                <circle
                  [attr.cx]="s.p8.x"
                  [attr.cy]="s.p8.y"
                  r="5"
                  fill="#fff"
                  [attr.stroke]="s.colour"
                  stroke-width="2.5"
                >
                  <title>{{ s.name }}, phase 8: {{ pct(s.last) }}</title>
                </circle>
              }
            </svg>
          </div>
          <details class="mt-2 text-sm">
            <summary class="cursor-pointer text-demo-muted">The numbers</summary>
            <div class="overflow-x-auto">
              <table class="mt-2 w-full text-left tabular-nums">
                <thead class="text-demo-muted">
                  <tr>
                    <th class="py-1 pr-3 font-medium">Set</th>
                    @for (s of steps; track s) {
                      <th class="py-1 pr-3 font-medium">{{ s }}</th>
                    }
                  </tr>
                </thead>
                <tbody>
                  @for (s of series; track s.key) {
                    <tr class="border-t border-rule/60">
                      <td class="py-1 pr-3">{{ s.name }}</td>
                      @for (v of s.all; track $index) {
                        <td class="py-1 pr-3">{{ pct(v) }}</td>
                      }
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          </details>
        </div>
      </figure>

      <!-- baseline -->
      <section>
        <h3 class="text-lg font-semibold">Against one AI pass on every page</h3>
        <p class="mt-1 text-[0.95rem] leading-relaxed text-demo-muted">
          A sample of each test set (plain core is the generated set, hard core the hard set, phase
          4 types the breadth set), phase 5. A single AI pass reads more, and cannot tell you which
          of its values are wrong.
        </p>
        <div class="mt-3 overflow-x-auto rounded-lg border border-rule bg-white">
          <table class="w-full text-left text-sm tabular-nums">
            <thead class="text-demo-muted">
              <tr>
                <th class="px-3 py-2 font-medium">Documents</th>
                <th class="px-3 py-2 font-medium">Accuracy, system / AI pass</th>
                <th class="px-3 py-2 font-medium">Wrong values shown as right</th>
                <th class="px-3 py-2 font-medium">AI cost, share of the AI pass</th>
              </tr>
            </thead>
            <tbody>
              @for (row of baseline.rows; track row.set) {
                <tr class="border-t border-rule/60">
                  <td class="px-3 py-2">{{ row.set }}</td>
                  <td class="px-3 py-2">{{ pct(row.system) }} / {{ pct(row.baseline) }}</td>
                  <td class="px-3 py-2">
                    <span class="font-semibold">{{ row.systemWrongGreen }}</span> /
                    {{ row.baselineWrongShownRight }}
                  </td>
                  <td class="px-3 py-2">{{ row.costShare }}%</td>
                </tr>
              }
            </tbody>
          </table>
        </div>
        <p class="mt-2 text-xs text-demo-muted">
          The system's "shown as right" counts green values; the AI pass presents every value as
          right. The baseline was not rerun after phase 8.
          <a [href]="baseline.source" class="text-action hover:underline">Source</a>
        </p>
      </section>

      <!-- phase 5 to 8 -->
      <section>
        <h3 class="text-lg font-semibold">Phase 5 to phase 8, same test sets</h3>
        <p class="mt-1 text-[0.95rem] leading-relaxed text-demo-muted">
          Green values doubled, from {{ fmt(p58.green.total[0]) }} to {{ fmt(p58.green.total[1]) }}.
          Accuracy rose on all three.
        </p>
        <div class="mt-3 overflow-x-auto rounded-lg border border-rule bg-white">
          <table class="w-full text-left text-sm tabular-nums">
            <thead class="text-demo-muted">
              <tr>
                <th class="px-3 py-2 font-medium">Set</th>
                <th class="px-3 py-2 font-medium">Accuracy</th>
                <th class="px-3 py-2 font-medium">Green values</th>
              </tr>
            </thead>
            <tbody>
              @for (s of sets; track s.key) {
                <tr class="border-t border-rule/60">
                  <td class="px-3 py-2">{{ names[s.key] }}</td>
                  <td class="px-3 py-2">
                    {{ pct(p58.accuracy[s.key][0]) }} → {{ pct(p58.accuracy[s.key][1]) }}
                  </td>
                  <td class="px-3 py-2">{{ p58.green[s.key][0] }} → {{ p58.green[s.key][1] }}</td>
                </tr>
              }
            </tbody>
          </table>
        </div>
        <p class="mt-2 text-xs text-demo-muted">
          <a [href]="p58.source" class="text-action hover:underline">Source</a>
        </p>
      </section>

      <!-- green rule -->
      <section>
        <h3 class="text-lg font-semibold">The green rule, as built</h3>
        <p class="mt-1 text-[0.95rem] leading-relaxed text-demo-muted">
          {{ rule.text }}
          <a [href]="rule.source" class="text-action hover:underline">Source</a>
        </p>
        <div class="mt-3 overflow-x-auto rounded-lg border border-rule bg-white">
          <table class="w-full text-left text-sm tabular-nums">
            <thead class="text-demo-muted">
              <tr>
                <th class="px-3 py-2 font-medium">Set, phase 8</th>
                <th class="px-3 py-2 font-medium">Green</th>
                <th class="px-3 py-2 font-medium">Wrong</th>
                <th class="px-3 py-2 font-medium">Wrong at most (95%)</th>
              </tr>
            </thead>
            <tbody>
              @for (s of sets; track s.key) {
                <tr class="border-t border-rule/60">
                  <td class="px-3 py-2">{{ names[s.key] }}</td>
                  <td class="px-3 py-2">{{ falseGreens[s.key].green }}</td>
                  <td class="px-3 py-2">{{ falseGreens[s.key].wrong }}</td>
                  <td class="px-3 py-2">{{ falseGreens[s.key].bound }}</td>
                </tr>
              }
            </tbody>
          </table>
        </div>
        <p class="mt-2 text-xs text-demo-muted">
          <a [href]="falseGreens.source" class="text-action hover:underline">Source</a>
        </p>
      </section>

      <!-- two providers -->
      <section>
        <h3 class="text-lg font-semibold">
          gpt-6-luna against Gemini 4 Hydrogen, 300 test documents
        </h3>
        <p class="mt-1 text-[0.95rem] leading-relaxed text-demo-muted">
          Gemini was right on {{ models.onlyGemini }} fields gpt-6-luna missed, and gpt-6-luna on
          {{ models.onlyLuna }} the other way (p = {{ models.p }}). Gemini is a little better and
          far dearer; gpt-6-luna stays the default.
        </p>
        <div class="mt-3 space-y-3 rounded-lg border border-rule bg-white p-4 text-sm">
          @for (m of modelRows; track m.name) {
            <div class="grid grid-cols-[9.5rem_1fr] items-center gap-x-3 gap-y-1">
              <span class="font-medium">{{ m.name }}</span>
              <span class="tabular-nums text-demo-muted"
                >{{ pct(m.accuracy) }} accurate, {{ m.cost }} a document</span
              >
              <span class="text-xs text-demo-muted">cost</span>
              <span
                class="block h-2 rounded-r bg-band"
                [style.width.%]="m.share"
                [style.min-width.px]="3"
                [attr.title]="m.cost + ' a document'"
              ></span>
            </div>
          }
          <p class="text-xs text-demo-muted">
            About {{ models.times }} times the cost per document.
            <a [href]="models.source" class="text-action hover:underline">Source</a>
          </p>
        </div>
      </section>
    </div>
  `,
})
export class ProofView {
  readonly w = W;
  readonly h = H;
  readonly l = L;
  readonly r = R;
  readonly t = T;
  readonly b = B;
  readonly x = x;
  readonly y = y;
  readonly grid = [0, 25, 50, 75, 100];
  readonly steps = STEPS;
  readonly layers = LAYERS;
  readonly p58 = PHASE5TO8;
  readonly baseline = BASELINE;
  readonly rule = GREEN_RULE;
  readonly falseGreens = FALSE_GREENS;
  readonly models = MODELS_COMPARED;
  readonly sets = SETS;
  readonly names = NAMES;
  readonly series = SETS.map((s, i) => {
    const vals = LAYERS[s.key];
    const last = PHASE5TO8.accuracy[s.key][1];
    const dots = vals.map((v, j) => ({ x: x(j), y: y(v), v, step: LAYERS.steps[j] }));
    return {
      key: s.key,
      name: NAMES[s.key],
      colour: SERIES[i],
      last,
      all: [...vals, last],
      dots,
      points: dots.map((d) => `${d.x},${d.y}`).join(' '),
      lastLayer: dots[dots.length - 1],
      p8: { x: x(STEPS.length - 1), y: y(last) },
    };
  });
  readonly modelRows = [
    {
      name: 'gpt-6-luna',
      accuracy: MODELS_COMPARED.accuracy.luna,
      cost: MODELS_COMPARED.costPerDoc.luna,
      share: 100 / MODELS_COMPARED.times,
    },
    {
      name: 'Gemini 4 Hydrogen',
      accuracy: MODELS_COMPARED.accuracy.gemini,
      cost: MODELS_COMPARED.costPerDoc.gemini,
      share: 100,
    },
  ];
  pct(n: number): string {
    return `${n.toFixed(1)}%`;
  }
  fmt(n: number): string {
    return n.toLocaleString('en-US');
  }
}
