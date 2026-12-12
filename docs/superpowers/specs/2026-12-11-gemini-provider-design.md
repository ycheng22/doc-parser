# Gemini as a second AI provider: short design

**Status:** owner's request of 2026-12-11, built after phase 8's test and real sets ran.

## Intent

Show that the engine is not tied to one vendor: the AI engines ask through one request shape, so a second provider
is a new adapter, not a rewrite. Then measure, on the same documents, whether Gemini 4 Hydrogen (thinking level
medium) is good enough to be a second call or the default, against gpt-6-luna.

## Goals, non-goals, anti-goals

- **Goals:** a Gemini provider behind the same `Provider.complete(AIRequest)` as OpenAI; the model chosen by name
  (`--model gemini-4-hydrogen`); recordings, replay-first and a spending cap working the same for both; a comparison
  table on a 100-document sample of each test corpus.
- **Non-goals:** colours for Gemini. Rates are measured per model, so Gemini shows no green until it has its own
  calibration run, which is a separate decision after the table. The live site stays on gpt-6-luna.
- **Anti-goals:** any change to what gpt-6-luna is asked or answers (the refactor must replay every recording and give
  identical results); Gemini spend counted against the OpenAI cap; the key printed, logged or committed.

## Approaches

| | Approach | Trade-off |
| --- | --- | --- |
| A (chosen) | REST `generateContent` through `httpx`, already installed | No new dependency; we map the request ourselves (about 150 lines). |
| B | The `google-genai` SDK | Less mapping, but a new dependency and its own retry rules beside ours. |
| C | An OpenAI-compatible Gemini endpoint through the OpenAI client | Least code, but structured output and thinking control are partial there, and token counts for thinking are not reported the same way. |

## Decisions

- **Request mapping:** instructions to `systemInstruction`; text and image parts to one user turn; the output schema to
  `responseJsonSchema` with `responseMimeType: application/json`; the reply is validated with the same JSON schema
  check as OpenAI's. `reasoning_effort` in `config/models.yaml` becomes `thinkingConfig.thinkingLevel` (`medium`).
- **No fingerprinted file changes.** The rates fingerprint hashes `ai/runtime.py`, `ai/openai_provider.py`,
  `ai/prices.py` and `ai/types.py`; none of them changes, so gpt-6-luna's requests, recordings, rates and colours stay
  exactly as measured (a replay of the generated test set after the refactor matched value for value and colour for
  colour). Gemini's settings live in `ai/gemini_provider.py` and the choice of vendor in `ai/providers.py`.
- **Thinking tokens** are billed as output. Gemini's `maxOutputTokens` is the request's own plus `THINKING_TOKENS`
  (4096), and the ledger reservation covers both, so the cap holds.
- **Per-document cap:** `PER_DOCUMENT_USD` ($0.002) is gpt-6-luna-sized; at Gemini's prices one request can pass it.
  Gemini gets its own, $0.10 (the price ratio plus thinking for about 2.6 calls a document), so it is allowed the same
  requests per document, not the same dollars.
- **Spending:** a separate ledger file (`ledger-gemini.jsonl`) with its own cap, set from the budget the owner
  approves. `docparser budget` shows both.
- **Provider choice:** `--provider openai` becomes `--provider live` (old name kept as an alias); the model's name picks
  the adapter (`gemini-` prefix → Gemini). `replay` is unchanged. The service and `docparser baseline` stay on OpenAI.
- **Price entry:** `config/models.yaml` gets `gemini-4-hydrogen` ($1.50 in, $7.50 out, cached input priced high at
  $0.15 because Google's implicit-cache discount is not documented), `reasoning_effort: medium`.
- **Key:** `GEME_API_KEY` from `.env` locally; on Cloud Run from Secret Manager (`GEME_API_KEY`), mounted only if the
  owner decides to switch the live site.
- **Sample:** `config/gemini-sample/<corpus>.txt`, 100 test documents per corpus, seeded (20261211), proportional by
  document type, drawn before any result was seen.
- **Table:** `scripts/compare_models.py`: accuracy, coverage, precision, wrong values, AI failures, AI calls and cost
  per document, and the fields only the AI supplied with their accuracy (where the two models can differ). Time is
  left out: gpt-6-luna's answers replay from recordings.

## Left to the builder

Retry and error mapping details; the exact thinking allowance (4096 tokens, raised if replies end `MAX_TOKENS`).
When Gemini is calibrated, `ai/gemini_provider.py` and `ai/providers.py` join the fingerprinted engine code.
