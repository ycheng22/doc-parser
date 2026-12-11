import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Draft, SchemaInfo } from './api.service';

@Component({
  selector: 'app-schemas',
  imports: [FormsModule],
  template: `
    <h1 class="text-2xl font-semibold tracking-tight">Document types</h1>
    <p class="mt-2 max-w-prose text-muted">
      Each type is a schema file: the fields to find, how to recognise them, and the checks that tie them together. A
      document of no known type gets a schema drafted by AI, which you can approve here.
    </p>

    <div class="mt-8 grid gap-10 lg:grid-cols-2">
      <section aria-labelledby="known">
        <h2 id="known" class="text-lg font-semibold">Known types</h2>
        <ul class="mt-3 divide-y divide-rule border-y border-rule">
          @for (s of schemas(); track s.key) {
            <li class="py-3">
              <p class="font-medium">
                {{ s.id.replaceAll('_', ' ') }}
                @if (s.origin !== 'registry') {
                  <span class="text-sm font-normal text-doubt">approved from a draft, not measured</span>
                }
              </p>
              <p class="text-sm text-muted">{{ fieldNames(s) }}</p>
            </li>
          }
        </ul>
      </section>

      @if (!api.publicMode()) {
      <section aria-labelledby="drafts">
        <h2 id="drafts" class="text-lg font-semibold">Drafts waiting for approval</h2>
        <ul class="mt-3 divide-y divide-rule border-y border-rule">
          @for (d of drafts(); track d.name) {
            <li class="py-3">
              <p class="font-medium">{{ d.key ?? d.name }}</p>
              @if (d.error) {
                <p class="text-sm text-bad">This draft does not load ({{ d.error }}).</p>
              } @else {
                <p class="text-sm text-muted">{{ d.fields.join(', ') }}</p>
                <form class="mt-2 flex gap-2" (ngSubmit)="approve(d)">
                  <input
                    [name]="'type-' + d.name"
                    [(ngModel)]="typeIds[d.name]"
                    pattern="[a-z][a-z0-9_]*"
                    class="rounded border border-rule bg-sheet px-2 py-1 text-sm"
                    placeholder="type id, such as utility_bill"
                    [attr.aria-label]="'Type id for ' + d.name"
                  />
                  <button type="submit" class="rounded bg-action px-3 py-1 text-sm font-medium text-white">Approve</button>
                </form>
              }
              @if (notes()[d.name]; as note) {
                <p class="mt-1 text-sm" [class]="note.bad ? 'text-bad' : 'text-ok'">{{ note.text }}</p>
              }
            </li>
          } @empty {
            <li class="py-3 text-sm text-muted">No drafts. Upload a document of a type not listed here to make one.</li>
          }
        </ul>
      </section>
      }
    </div>
  `,
})
export class SchemasPage {
  readonly api = inject(Api);
  readonly schemas = signal<SchemaInfo[]>([]);
  readonly drafts = signal<Draft[]>([]);
  readonly notes = signal<Record<string, { text: string; bad: boolean }>>({});
  typeIds: Record<string, string> = {};

  constructor() {
    this.load();
  }
  private load(): void {
    this.api.schemas().subscribe((s) => this.schemas.set(s));
    this.api.drafts().subscribe((d) => this.drafts.set(d));
  }
  fieldNames(s: SchemaInfo): string {
    return s.fields.map((f) => f.name.replaceAll('_', ' ')).join(', ');
  }
  approve(d: Draft): void {
    const id = (this.typeIds[d.name] ?? '').trim();
    if (!id) return;
    this.api.approve(d.name, id).subscribe({
      next: (r) => {
        this.notes.update((n) => ({
          ...n,
          [d.name]: { text: `Approved as ${r.saved}.${r.warning ? ' ' + r.warning + '.' : ''}`, bad: false },
        }));
        this.load();
      },
      error: (e) =>
        this.notes.update((n) => ({ ...n, [d.name]: { text: e.error?.detail ?? 'Not approved.', bad: true } })),
    });
  }
}
