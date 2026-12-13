import { Component, output } from '@angular/core';
import { code } from './links';

const RULES = [
  {
    text: 'Code reads first. AI is asked only for what code could not read.',
    link: code('src/docparser/pipeline.py', 250, 256),
    where: 'pipeline.py',
  },
  {
    text: 'AI proposes, code verifies: every AI value cites a quote, and the quote must be found on the page.',
    link: code('src/docparser/resolve/resolver.py', 91),
    where: 'resolver.py, evidence_holds',
  },
  {
    text: "Green is measured: a check passed, and that kind of evidence's 95% lower bound is at least 99% on at least 30 examples.",
    link: code('src/docparser/confidence/rates.py', 60),
    where: 'rates.py, lower_bound',
  },
  {
    text: 'Every AI answer is recorded, so nothing is paid for twice and any run can be replayed; a ledger caps the spend.',
    link: code('src/docparser/ai/recording.py', 53),
    where: 'recording.py',
  },
];

/** The architecture diagram and the four design rules, in the dark band. */
@Component({
  selector: 'dp-built',
  template: `
    <div class="rounded-xl bg-band p-5 text-band-text md:p-8">
      <div>
        <figure
          class="mx-auto max-w-[904px] overflow-x-auto rounded-lg border border-band-line"
          tabindex="0"
          aria-label="Architecture diagram, scrolls sideways on small screens"
        >
          <img
            src="/demo/architecture.svg"
            width="904"
            height="880"
            loading="lazy"
            class="block h-auto w-full min-w-[620px]"
            alt="The engine: a document goes through intake and classify, OCR when it has no text layer, then the code readers. Fields code could not read go to the AI engines, whose calls are recorded and capped. Code, AI and column-map candidates all go to the resolver and its checks, then to colour from measured rates."
          />
        </figure>
        <div class="mt-8">
          <ol class="grid gap-x-8 gap-y-6 md:grid-cols-2 lg:grid-cols-4">
            @for (r of rules; track $index) {
              <li class="grid grid-cols-[1.75rem_1fr] gap-x-2">
                <span class="font-plex-cond text-lg font-semibold text-band-muted">{{
                  $index + 1
                }}</span>
                <div>
                  <p class="text-[1.02rem] leading-relaxed text-station-lit">{{ r.text }}</p>
                  <a
                    [href]="r.link"
                    class="mt-1 inline-block font-plex-cond text-sm text-band-muted underline-offset-2 hover:text-station-lit hover:underline"
                    >{{ r.where }}</a
                  >
                </div>
              </li>
            }
          </ol>
          <p
            class="mt-7 border-t border-band-line pt-4 text-[0.95rem] leading-relaxed text-band-muted"
          >
            Structured files skip the AI entirely: the transaction export (XML) is read from its own
            structure, with no AI call.
            <button
              type="button"
              class="ml-1 text-station-lit underline underline-offset-2 hover:no-underline"
              (click)="see.emit({ name: 'transactions-xml', label: 'Transaction export (XML)' })"
            >
              See it read
            </button>
          </p>
        </div>
      </div>
    </div>
  `,
})
export class BuiltView {
  readonly see = output<{ name: string; label: string }>();
  readonly rules = RULES;
}
