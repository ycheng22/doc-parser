import { Component, OnDestroy, inject, signal } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { Api, Health } from './api.service';

@Component({
  selector: 'app-shell',
  imports: [RouterOutlet, RouterLink, RouterLinkActive],
  template: `
    @if (waking()) {
      <div class="bg-sheet border-b border-rule text-sm px-6 py-2" role="status">
        Waking the server. It sleeps when nobody is using it, so the first request can take up to 30
        seconds.
      </div>
    }
    @if (health()?.paid_ai) {
      <div class="bg-doubt text-white text-sm px-6 py-2" role="status">
        Paid AI is on ({{ health()!.model }}). Questions the recordings can't answer are sent to
        OpenAI. Spent so far \${{ health()!.ledger_usd }} of a \${{
          health()!.ceiling_usd
        }}
        ceiling.
      </div>
    }
    <header class="border-b border-rule bg-sheet">
      <nav class="mx-auto max-w-[1400px] px-6 h-14 flex items-center gap-8" aria-label="Main">
        <a routerLink="/" class="font-semibold tracking-tight text-lg" title="The demo page"
          >doc-parser</a
        >
        <div class="flex gap-6 text-sm">
          @for (link of links; track link.path) {
            <a
              [routerLink]="link.path"
              routerLinkActive="text-ink border-ink"
              [routerLinkActiveOptions]="{ exact: link.path === '/app' }"
              class="text-muted border-b-2 border-transparent py-4 hover:text-ink"
              >{{ link.label }}</a
            >
          }
        </div>
        <p class="ml-auto text-xs text-muted">
          @if (health(); as h) {
            @if (!h.db) {
              <span class="text-bad">Database unreachable</span>
            } @else if (
              !h.inline_jobs &&
              (h.worker_seen_seconds_ago === null || h.worker_seen_seconds_ago > 30)
            ) {
              <span class="text-doubt">Worker not running: runs will wait</span>
            } @else {
              Replay {{ h.paid_ai ? 'then OpenAI' : 'only' }}
            }
          } @else {
            Connecting to the API…
          }
        </p>
      </nav>
    </header>
    <main class="mx-auto max-w-[1400px] px-6 py-8">
      <router-outlet />
    </main>
  `,
})
/** The working app under /app: its header, the server's status and the health check. */
export class AppShell implements OnDestroy {
  private api = inject(Api);
  readonly health = signal<Health | null>(null);
  readonly links = [
    { path: '/app', label: 'Runs' },
    { path: '/app/schemas', label: 'Document types' },
    { path: '/app/report', label: 'Accuracy' },
    { path: '/', label: 'Demo' },
  ];
  /** Shown while the first health check has not answered after 3 s (a cold start on the live server). */
  readonly waking = signal(false);
  private answered = false;
  /** Once a minute, and not while the tab is hidden: each check wakes the database, which then cannot sleep. */
  private timer = setInterval(() => document.hidden || this.load(), 60000);
  private wakeTimer = setTimeout(() => this.waking.set(!this.answered), 3000);

  constructor() {
    this.load();
  }
  private load(): void {
    this.api.health().subscribe({
      next: (h) => {
        this.answered = true;
        this.waking.set(false);
        this.health.set(h);
      },
      error: () => this.health.set(null),
    });
  }
  ngOnDestroy(): void {
    clearInterval(this.timer);
    clearTimeout(this.wakeTimer);
  }
}
