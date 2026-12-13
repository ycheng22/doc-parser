import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { GITHUB, code } from './links';
import { CORD, FALSE_GREENS, P8_TEST } from './numbers';

const NEXT = [
  'Strip a leading bullet from header-less item labels: the cause of both false greens.',
  'A receipt layout model, or a vision-first path, for real printed receipts.',
  'Ask Gemini for a second reading on values that stay yellow.',
];

const NOTES = [
  {
    title: 'Replay first',
    text: 'Every AI answer is recorded under a key of its inputs and replayed before a paid call; a run is keyed by file hash and options, so a repeat upload reuses its run.',
    links: [
      { label: 'recording.py', href: code('src/docparser/ai/recording.py', 53) },
      { label: 'jobs.py, idempotency_key', href: code('src/docparser/service/jobs.py', 80) },
    ],
  },
  {
    title: 'Spend caps',
    text: 'OpenAI and Gemini each spend against their own ledger: a call reserves its cost first and is refused past the cap.',
    links: [
      { label: 'ledger.py', href: code('src/docparser/ai/ledger.py', 14, 46) },
      { label: 'providers.py', href: code('src/docparser/ai/providers.py', 15, 30) },
    ],
  },
  {
    title: 'Near-zero hosting',
    text: 'The API runs on Cloud Run, from zero to at most one instance; Postgres is Neon free; this page is static on Cloudflare Pages.',
    links: [
      { label: 'deploy-api.yml', href: code('.github/workflows/deploy-api.yml', 52) },
      { label: 'deploy-app.yml', href: code('.github/workflows/deploy-app.yml') },
    ],
  },
  {
    title: 'A public limit',
    text: 'The live app allows 3 new AI runs per address in 5 minutes and a daily cap for everyone; addresses are kept only as a salted hash.',
    links: [
      { label: 'ratelimit.py', href: code('src/docparser/service/ratelimit.py', 1, 3) },
      { label: 'settings.py', href: code('src/docparser/service/settings.py', 28, 32) },
    ],
  },
  {
    title: 'CI and the public check',
    text: 'Every push runs lint, a secret scan over the full history, and a check that blocks personal information from the public repo.',
    links: [
      { label: 'checks.yml', href: code('.github/workflows/checks.yml') },
      { label: 'pre-commit hooks', href: code('.pre-commit-config.yaml') },
    ],
  },
  {
    title: 'No document text in logs',
    text: 'Logs are JSON lines with allow-listed fields only; an error is logged as its type, never its message.',
    links: [{ label: 'logs.py', href: code('src/docparser/service/logs.py', 1, 2) }],
  },
];

/** Known limits, engineering notes, and the way out to the app and the code. */
@Component({
  selector: 'dp-closing',
  imports: [RouterLink],
  template: `
    <section id="limits" aria-labelledby="limits-title" class="scroll-mt-16 py-14">
      <h2 id="limits-title" class="text-2xl font-semibold tracking-tight">Known limits</h2>
      <div class="mt-5 grid gap-6 md:grid-cols-3">
        <div class="border-l-2 border-bad pl-4">
          <p class="text-[1.6rem] font-semibold tabular-nums">
            <a [href]="cord.source" class="hover:underline">{{ cord.accuracy }}%</a>
          </p>
          <p class="mt-1 text-[0.95rem] leading-relaxed text-demo-muted">
            Real printed receipts (the CORD set) read at {{ cord.accuracy }}%, with
            {{ cord.green === 0 ? 'none' : cord.green }} green. Real-world receipts are the weakest
            case.
          </p>
        </div>
        <div class="border-l-2 border-doubt pl-4">
          <p class="text-[1.6rem] font-semibold tabular-nums">
            <a [href]="p8" class="hover:underline">{{ hard.wrong }} of {{ hard.green }}</a>
          </p>
          <p class="mt-1 text-[0.95rem] leading-relaxed text-demo-muted">
            Green values wrong on the hard test set: header-less receipt items kept a leading "→"
            bullet in their labels. Every amount was right. The test set is never tuned on, so it is
            not fixed yet.
          </p>
        </div>
        <div class="border-l-2 border-rule pl-4">
          <p class="text-base font-semibold">What is next</p>
          <ul class="mt-2 list-disc space-y-1 pl-4 text-[0.95rem] leading-relaxed text-demo-muted">
            @for (n of next; track $index) {
              <li>{{ n }}</li>
            }
          </ul>
        </div>
      </div>
    </section>

    <section aria-labelledby="eng-title" class="border-t border-rule py-14">
      <h2 id="eng-title" class="text-2xl font-semibold tracking-tight">Engineering notes</h2>
      <dl class="mt-5 grid gap-x-8 gap-y-6 md:grid-cols-2 lg:grid-cols-3">
        @for (n of notes; track n.title) {
          <div>
            <dt class="font-semibold">{{ n.title }}</dt>
            <dd class="mt-1 text-[0.95rem] leading-relaxed text-demo-muted">
              {{ n.text }}
              <span class="mt-1 flex flex-wrap gap-x-3 font-plex-cond text-sm">
                @for (l of n.links; track l.href) {
                  <a [href]="l.href" class="text-action hover:underline">{{ l.label }}</a>
                }
              </span>
            </dd>
          </div>
        }
      </dl>
    </section>

    <section class="flex flex-wrap items-center justify-between gap-4 border-t border-rule py-10">
      <p class="max-w-xl text-lg leading-snug">
        Try it on the samples, or read the code: every number on this page links to the results file
        it came from.
      </p>
      <div class="flex gap-3">
        <a
          [href]="github"
          class="rounded-md border border-band px-4 py-2 font-medium text-band hover:bg-band hover:text-station-lit"
          >GitHub</a
        >
        <a
          routerLink="/app"
          class="rounded-md bg-band px-4 py-2 font-medium text-station-lit hover:bg-band-line"
          >Open the app</a
        >
      </div>
    </section>
  `,
})
export class ClosingView {
  readonly cord = CORD;
  readonly hard = FALSE_GREENS.hard;
  readonly p8 = P8_TEST;
  readonly next = NEXT;
  readonly notes = NOTES;
  readonly github = GITHUB;
}
