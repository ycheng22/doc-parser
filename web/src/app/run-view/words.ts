import { Block, COLOUR_WORDS, Colour, FieldResult, REASON_WORDS, STEP_WORDS } from '../api.service';

/** The engine's steps, in order: every value's path shows all of them, skipped ones dimmed. */
export const ALL_STEPS = [
  'classify',
  'native',
  'ocr',
  'rules',
  'column_map',
  'ai_text',
  'ai_vision',
  'checks',
];
export const RULE: Record<Colour, string> = {
  green: 'bg-ok',
  yellow: 'bg-doubt',
  red: 'bg-bad',
  grey: 'bg-none',
};
export const TEXT: Record<Colour, string> = {
  green: 'text-ok',
  yellow: 'text-doubt',
  red: 'text-bad',
  grey: 'text-none',
};
export const BOX: Record<Colour, string> = {
  green: 'border-ok bg-ok/10',
  yellow: 'border-doubt bg-doubt/15',
  red: 'border-bad bg-bad/15',
  grey: 'border-none bg-none/10',
};

/** A box on a page, as fractions of its width and height. */
export interface Box {
  page: number;
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

/** Where a value's evidence sits on the page: its own location, then the blocks it cites. */
export function evidenceBoxes(f: FieldResult | null, blocks: Map<string, Block>): Box[] {
  if (!f) return [];
  const out: Box[] = [];
  for (const e of f.evidence) {
    if (e.location?.kind === 'page_box') out.push(e.location as Box);
    for (const id of e.block_ids) {
      const loc = blocks.get(id)?.location;
      if (loc?.kind === 'page_box') out.push(loc as Box);
    }
  }
  return out;
}

export function stepWord(name: string): string {
  return STEP_WORDS[name] ?? name.replaceAll('_', ' ');
}
export function colourWord(c: Colour | null): string {
  return COLOUR_WORDS[c ?? 'grey'];
}
export function reasonWord(r: string | null): string {
  return r ? (REASON_WORDS[r] ?? r) : '';
}

/** The value's path over every step, a step it never reached counted as skipped. */
export function pathOf(
  f: FieldResult,
): { step: string; word: string; status: string; detail: string | null }[] {
  const byStep = new Map(f.path.map((s) => [s.step, s]));
  return ALL_STEPS.map((step) => {
    const s = byStep.get(step);
    return {
      step,
      word: stepWord(step),
      status: s?.status ?? 'skipped',
      detail: s?.detail ?? null,
    };
  });
}

/** The text of the blocks a value cites, for evidence that carries no quote of its own. */
export function quoteOf(ids: string[], blocks: Map<string, Block>): string {
  return (
    ids
      .map((id) => blocks.get(id)?.text ?? '')
      .filter(Boolean)
      .join(' … ') || '(no quote)'
  );
}
