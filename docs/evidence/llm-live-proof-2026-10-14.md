# LLM live-call proof — 2026-10-14

**Verdict: PROVEN.** The LLM analysis backend made real calls in CI and
produced real analysis results on live data. The lexicon baseline is no
longer the only verified backend.

## The passing run

- Workflow: "LLM proof" run #4,
  https://github.com/HUIIIM/echowatch/actions/runs/38659375825
  (manual dispatch, main @ cdc0079, 2026-10-14 20:21 EDT) — conclusion:
  **SUCCESS**.
- Provider/model: Google Gemini, model `gemini-3.8-flash`, via the
  OpenAI-compatible endpoint
  `https://generativelanguage.googleapis.com/v1beta/openai/`.
- Key: a free-tier AI Studio key created under the owner's Google
  account, transferred by copy-paste only (never typed, logged, or
  stored in the repo) into the GitHub Actions repo secret
  `ECHOWATCH_LLM_API_KEY`. GitHub masks it in all logs.
- Data: 50 live Hacker News items fetched in the run; 5 analyzed.

## Results (from the run log)

- `llm_available: True`
- Item "Don't post generated/AI-edited comments..." —
  `analyze.backend=llm`, `degraded=False`, sentiment **-0.5**, topics
  are semantic LLM topics ("AI-generated content", "Hacker News",
  "Content moderation", "Generative AI"), summary is a generated
  sentence; `score_item_detailed.backend=llm`, score **-0.4**.
- Item "An AI agent published a hit piece on me" — LLM analysis
  (sentiment **-0.65**, semantic topics, generated summary).
- Items 3–5 fell back to the lexicon baseline in the same run. Cause,
  visible thanks to ECHOWATCH_LLM_DEBUG logging: exactly one
  `HTTP 429 Too Many Requests` among the calls, and the diagnose step
  saw `503 high demand` replies — free-tier throttling, handled by the
  designed honest degradation (results labeled `backend=lexicon`,
  `degraded=True`, never dressed up).
- Final lines: `llm_backend_results: 2/5` /
  `PROOF OK: LLM backend produced real analysis results`.

## Root-cause trail (why runs #1–#3 failed)

- Runs #1–#2: every call degraded silently. The provider error was
  invisible because `chat_json` swallowed exceptions by design.
- Run #3 added endpoint diagnostics + `ECHOWATCH_LLM_DEBUG` stderr
  logging (kept in the product). True cause, in the API's own words:
  *"This model models/gemini-2.5-flash is no longer available to new
  users. Please update your code to use models/gemini-3.8-flash"* —
  Google retired the 2.x Flash models for new accounts; the key and
  the endpoint were fine all along (GET /models returned the full
  catalog under the same key). gemini-2.0-flash failed the same way.
- Run #4 switched to `gemini-3.8-flash` and passed. Diagnose step in
  the same run: compat chat completions HTTP 200 with and without
  `response_format`.

## Notes for operators

- New Google AI Studio accounts cannot use gemini-2.0/2.5-flash; use
  a current-generation model (gemini-3.8-flash at time of writing).
- Free-tier quotas throttle bursts of calls (429/503); EchoWatch's
  labeled degradation covers this by design. Set
  `ECHOWATCH_LLM_DEBUG=1` to see degradation reasons on stderr.
- Local development machines still hold no key; the product remains
  BYO-key. Enable with `ECHOWATCH_LLM_API_KEY` (+ optional
  `ECHOWATCH_LLM_BASE_URL` / `ECHOWATCH_LLM_MODEL`).
