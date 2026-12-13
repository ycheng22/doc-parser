import { Block, FieldResult } from '../api.service';
import { quoteOf, reasonWord } from '../run-view/words';

/**
 * The margin note beside a value in the replay. Built only from the value's own path, evidence, readings and checks,
 * so a note cannot say more than the run did: every number in it comes from the field.
 */
export interface Note {
  lead: string;
  body: string;
  tail: string;
}

const AI = new Set(['text_ai', 'vision_ai']);

function pct(rate: number): string {
  return `${(rate * 100).toFixed(1)}%`;
}

function clip(text: string, max = 60): string {
  const t = text.replace(/\s+/g, ' ').trim();
  return t.length > max ? `${t.slice(0, max - 1)}…` : t;
}

function how(f: FieldResult, blocks: Map<string, Block>): string {
  const want = JSON.stringify(f.value);
  const kept = f.candidates.find((c) => !c.rejected_reason && JSON.stringify(c.value) === want);
  if (f.value === null || f.value === undefined || !kept) return 'No engine found it.';
  const ocr = f.path.some((s) => s.step === 'ocr' && s.status === 'used');
  const evidence = kept.evidence[0] ?? f.evidence[0];
  const quote = evidence ? evidence.quote || quoteOf(evidence.block_ids, blocks) : '';
  const where = ocr ? 'the OCR text' : 'the page text';
  if (f.value === 'UNKNOWN') return 'AI looked and could not tell from the page, so it says so.';
  if (Array.isArray(f.value) && kept.engine !== 'text_ai' && kept.engine !== 'vision_ai')
    return `Read by code as a table of ${f.value.length} rows from ${where}. No AI.`;
  switch (kept.engine) {
    case 'native':
      return "Read from the file's own structure. No AI.";
    case 'rules':
      return `Read by a rule from ${where}. No AI.`;
    case 'column_map':
      return 'Read from the table once AI had matched its columns; every cell is taken from the page.';
    case 'text_ai':
      return quote && quote !== '(no quote)'
        ? `AI read it and quoted “${clip(quote)}”; code found the quote on the page.`
        : 'AI read it from the page text.';
    case 'vision_ai':
      return 'Vision AI read it from a crop of the page.';
    default:
      return `Read by ${kept.engine.replaceAll('_', ' ')}.`;
  }
}

function checked(f: FieldResult): string {
  const failed = f.checks.find((c) => !c.passed && !c.warn);
  if (failed) return `${failed.detail[0].toUpperCase()}${failed.detail.slice(1)}.`;
  const passed = f.checks.find((c) => c.passed);
  if (passed)
    return `${passed.detail[0].toUpperCase()}${passed.detail.slice(1)}: the check passes.`;
  return '';
}

function setAside(f: FieldResult): string {
  const rejected = f.candidates.find((c) => c.rejected_reason && AI.has(c.engine));
  return rejected ? `An AI reading was set aside: ${rejected.rejected_reason}.` : '';
}

function verdict(f: FieldResult): string {
  const c = f.confidence;
  switch (f.color) {
    case 'green':
      return c
        ? `Green: this kind of evidence was right at least ${pct(c.rate)} of the time, on ${c.support.toLocaleString('en-US')} measured values.`
        : 'Green.';
    case 'yellow':
      return c
        ? `Yellow: this kind of evidence was right at least ${pct(c.rate)} of the time, short of the 99% green needs.`
        : `Yellow: ${f.checks.length ? reasonWord(f.reason).toLowerCase() || 'check this' : 'no check covers it'}.`;
    case 'red':
      return `Red: ${reasonWord(f.reason).toLowerCase() || 'likely wrong'}.`;
    default:
      return reasonWord(f.reason) ? `${reasonWord(f.reason)}.` : 'Not found.';
  }
}

export function noteFor(f: FieldResult, blocks: Map<string, Block>, label: string): Note {
  return {
    lead: label.charAt(0).toUpperCase() + label.slice(1),
    body: [how(f, blocks), checked(f), setAside(f)].filter(Boolean).join(' '),
    tail: verdict(f),
  };
}
