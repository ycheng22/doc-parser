import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, forkJoin, map, shareReplay } from 'rxjs';
import { Block, Run, SavedDocument } from '../api.service';

/** The saved runs the demo page is built from (web/public/demo/, written by scripts/export_demo.py). */
export interface DemoIndex {
  exported_at: string;
  engine: string;
  api: string;
  samples: { name: string; title: string; note: string; media_type: string; pages: number }[];
}

export interface DemoSample {
  name: string;
  title: string;
  note: string;
  run: Run & { file?: { name: string } };
  doc: SavedDocument;
  blocks: Map<string, Block>;
  pageSrc: (page: number) => string;
}

@Injectable({ providedIn: 'root' })
export class DemoData {
  private http = inject(HttpClient);
  private indexOnce?: Observable<DemoIndex>;
  private samples = new Map<string, Observable<DemoSample>>();
  private runs = new Map<string, Observable<DemoSample['run']>>();

  index(): Observable<DemoIndex> {
    return (this.indexOnce ??= this.http.get<DemoIndex>('/demo/index.json').pipe(shareReplay(1)));
  }

  /** A saved run alone, without its document: enough for a summary card. */
  run(name: string): Observable<DemoSample['run']> {
    let found = this.runs.get(name);
    if (!found) {
      found = this.http.get<DemoSample['run']>(`/demo/${name}/run.json`).pipe(shareReplay(1));
      this.runs.set(name, found);
    }
    return found;
  }

  sample(name: string): Observable<DemoSample> {
    let found = this.samples.get(name);
    if (!found) {
      found = forkJoin({
        index: this.index(),
        run: this.run(name),
        doc: this.http.get<SavedDocument>(`/demo/${name}/document.json`),
      }).pipe(
        map(({ index, run, doc }) => {
          const entry = index.samples.find((s) => s.name === name);
          return {
            name,
            title: entry?.title ?? name,
            note: entry?.note ?? '',
            run,
            doc,
            blocks: new Map(doc.blocks.map((b) => [b.id, b] as [string, Block])),
            pageSrc: (page: number) => `/demo/${name}/pages/${page}.webp`,
          };
        }),
        shareReplay(1),
      );
      this.samples.set(name, found);
    }
    return found;
  }
}
