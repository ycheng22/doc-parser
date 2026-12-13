import { Component, input } from '@angular/core';
import { Block, FieldResult, shown } from '../api.service';
import { quoteOf, stepWord } from './words';

/** One value opened up: its evidence, its checks, every reading the engines made, and its path. */
@Component({
  selector: 'dp-field-detail',
  template: `
    @let f = field();
    <div class="space-y-3">
      @if (f.evidence.length) {
        <div>
          <p class="text-muted">Evidence</p>
          @for (e of f.evidence; track $index) {
            <blockquote class="mt-1 border-l-2 border-rule pl-3">
              {{ e.quote || quote(e.block_ids) }}
            </blockquote>
          }
        </div>
      }
      @if (f.checks.length) {
        <div>
          <p class="text-muted">Checks</p>
          @for (c of f.checks; track $index) {
            <p [class]="c.passed ? 'text-ok' : c.warn ? 'text-doubt' : 'text-bad'">
              {{ c.passed ? 'Passed' : c.warn ? 'Not checked' : 'Failed' }}: {{ c.detail }}
            </p>
          }
        </div>
      }
      <div>
        <p class="text-muted">Every reading</p>
        <table class="mt-1 w-full">
          @for (c of f.candidates; track $index) {
            <tr class="align-top" [class.text-muted]="c.rejected_reason">
              <td class="pr-3 whitespace-nowrap">{{ step(c.engine) }}</td>
              <td class="pr-3 break-all">{{ show(c.value) }}</td>
              <td>{{ c.rejected_reason ? 'set aside: ' + c.rejected_reason : 'kept' }}</td>
            </tr>
          } @empty {
            <tr>
              <td class="text-muted">No engine found a reading.</td>
            </tr>
          }
        </table>
      </div>
      <div>
        <p class="text-muted">Path</p>
        @for (s of f.path; track $index) {
          <p>
            <span class="font-medium">{{ step(s.step) }}</span>, {{ s.status
            }}{{ s.detail ? ': ' + s.detail : '' }}
          </p>
        }
      </div>
    </div>
  `,
})
export class FieldDetail {
  readonly field = input.required<FieldResult>();
  readonly blocks = input<Map<string, Block>>(new Map());

  quote(ids: string[]): string {
    return quoteOf(ids, this.blocks());
  }
  step(name: string): string {
    return stepWord(name);
  }
  show(v: unknown): string {
    return shown(v);
  }
}
