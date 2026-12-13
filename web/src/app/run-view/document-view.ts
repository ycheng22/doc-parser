import { Component, computed, input } from '@angular/core';
import { Colour, SavedDocument } from '../api.service';
import { BOX, Box } from './words';

/** The document: its page images with value boxes on them, or its text blocks with cited ones outlined. */
@Component({
  selector: 'dp-document',
  template: `
    @if (pages().length) {
      @for (p of pages(); track p) {
        <div class="relative mb-4 border border-rule bg-sheet">
          <img [src]="pageSrc()(p)" [alt]="'Page ' + p" class="block w-full" />
          @for (b of boxesOn(p); track $index) {
            <div
              class="absolute border-2 rounded-sm transition-colors"
              [class]="b.cls ?? boxClass()"
              [style.left.%]="b.x0 * 100"
              [style.top.%]="b.y0 * 100"
              [style.width.%]="(b.x1 - b.x0) * 100"
              [style.height.%]="(b.y1 - b.y0) * 100"
            ></div>
          }
        </div>
      }
    } @else if (doc(); as d) {
      <div class="border border-rule bg-sheet p-4 text-sm leading-relaxed text-ink">
        @for (b of visibleBlocks(); track b.id) {
          <p class="py-0.5 px-1 rounded" [class]="marked().has(b.id) ? boxClass() + ' border' : ''">
            {{ b.text }}
          </p>
        }
      </div>
    } @else {
      <p class="text-sm text-muted">{{ empty() }}</p>
    }
  `,
})
export class DocumentView {
  readonly doc = input<SavedDocument | null>(null);
  readonly pageSrc = input.required<(page: number) => string>();
  /** Boxes to draw; a box may carry its own classes (the demo colours each value's box apart). */
  readonly boxes = input<(Box & { cls?: string })[]>([]);
  readonly marked = input<Set<string>>(new Set());
  readonly colour = input<Colour | null>(null);
  readonly empty = input('The document appears here once it has been read.');

  readonly pages = computed(() => {
    const d = this.doc();
    if (!d || !(d.media_type === 'application/pdf' || d.media_type.startsWith('image/'))) return [];
    return Array.from({ length: d.pages }, (_, i) => i + 1);
  });
  readonly visibleBlocks = computed(() => (this.doc()?.blocks ?? []).filter((b) => !b.hidden));

  boxesOn(page: number): (Box & { cls?: string })[] {
    return this.boxes().filter((b) => b.page === page);
  }
  boxClass(): string {
    return BOX[this.colour() ?? 'grey'];
  }
}
