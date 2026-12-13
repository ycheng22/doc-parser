/**
 * Every number the demo page shows, with the results file it comes from. The page reads numbers only from here and
 * from the saved runs, so each one can be checked in one place. A number not in docs/results/ does not belong here.
 */

const RESULTS = 'https://github.com/ycheng22/doc-parser/blob/main/docs/results';
const P8 = `${RESULTS}/phase-8-engine-gaps.md`;
const P5 = `${RESULTS}/phase-5-confidence.md`;
const MODELS = `${RESULTS}/model-comparison.md`;
export const P8_TEST = `${P8}#test-set-second-run-after-fixes-found-on-the-development-samples`;
export const P5_LAYERS = `${P5}#layers-on-test`;
export const P5_BASELINE = `${P5}#against-the-ai-baseline`;
export const MODELS_RESULTS = `${MODELS}#results`;
export const P8_REAL = `${P8}#real-set`;
export const P8_FIXES = `${P8}#what-was-wrong-and-what-changed`;

export interface Sourced {
  value: string;
  note: string;
  source: string;
}

export const TOP: Record<'greenWrong' | 'accuracy' | 'aiCost', Sourced> = {
  greenWrong: {
    value: '2 of 1,012',
    note: 'Green values that were wrong on three frozen test sets (406 + 475 + 131 green), phase 8.',
    source: P8_TEST,
  },
  accuracy: {
    value: '85–93%',
    note: 'Accuracy on the three test sets: generated 90.2%, hard 85.0%, breadth 92.6%, phase 8.',
    source: P8_TEST,
  },
  aiCost: {
    value: '$0.0003',
    note: 'AI cost per document with gpt-6-luna: $0.00027, $0.00031 and $0.00029 on the three test samples.',
    source: MODELS_RESULTS,
  },
};

/** The test sets, as the results files name them in phase 8 and phase 5. */
export const SETS = [
  { key: 'plain', phase8: 'generated', phase5: 'Plain core' },
  { key: 'hard', phase8: 'hard', phase5: 'Hard core' },
  { key: 'types', phase8: 'breadth', phase5: 'Phase 4 types' },
] as const;

/** Accuracy as each layer is added, on the test sets (phase 5, "Layers on test"). */
export const LAYERS = {
  steps: ['Native', '+ rules', '+ OCR', '+ text AI', '+ vision'],
  plain: [21.7, 38.1, 43.9, 84.3, 84.5],
  hard: [21.6, 39.1, 43.9, 83.0, 83.5],
  types: [3.6, 24.8, 33.0, 84.8, 84.8],
  source: P5_LAYERS,
};

/** Phase 5 to phase 8 on the same test sets. */
export const PHASE5TO8 = {
  accuracy: { plain: [84.5, 90.2], hard: [83.5, 85.0], types: [84.8, 92.6] },
  green: { plain: [193, 406], hard: [192, 475], types: [129, 131], total: [514, 1012] },
  source: P8_TEST,
};

/** False greens on the test sets, phase 8, with the one-sided 95% upper bound. */
export const FALSE_GREENS = {
  plain: { wrong: 0, green: 406, bound: '0.74%' },
  hard: { wrong: 2, green: 475, bound: '1.32%' },
  types: { wrong: 0, green: 131, bound: '2.26%' },
  source: P8_TEST,
};

/** The system against one AI pass on every page, on the same documents (phase 5). */
export const BASELINE = {
  rows: [
    {
      set: 'Plain core, 60 documents',
      system: 83.0,
      baseline: 99.0,
      systemWrongGreen: 0,
      baselineWrongShownRight: 2,
      costShare: 58,
    },
    {
      set: 'Hard core, 60 documents',
      system: 83.9,
      baseline: 97.9,
      systemWrongGreen: 0,
      baselineWrongShownRight: 11,
      costShare: 15,
    },
    {
      set: 'Phase 4 types, 52 documents',
      system: 84.5,
      baseline: 96.8,
      systemWrongGreen: 0,
      baselineWrongShownRight: 12,
      costShare: 49,
    },
  ],
  source: P5_BASELINE,
};

/** The rule a value must meet to be green. */
export const GREEN_RULE = {
  text: 'A check confirms the value, and that kind of evidence was right at least 99% of the time on calibration (the one-sided 95% lower bound, on at least 30 examples).',
  source: `${P8}#results`,
};

/** gpt-6-luna against Gemini 4 Hydrogen on 300 test documents. */
export const MODELS_COMPARED = {
  onlyGemini: 33,
  onlyLuna: 13,
  p: '0.005',
  accuracy: { luna: 89.5, gemini: 90.2 },
  costPerDoc: { luna: '$0.0003', gemini: '$0.0168' },
  times: 58,
  source: MODELS_RESULTS,
};

/** Real receipts, the weakest case. */
export const CORD = { accuracy: 34.6, green: 0, source: P8_REAL };
