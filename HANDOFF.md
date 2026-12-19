# Status after the payment fix · December 18, 2026

The developer ran all 512 tests successfully on Python 3.14.4 and tested live analysis and drafting with Adaption GLM 5.2. On the synthetic Luma Audio email, DealPilot retained the $4,100 fee and marked payment timing as missing. The draft asked for the payment schedule. Structured analysis requests now set `response_format` to `{"type": "json_object"}`.

The generic JSON export remains separate from any official Arena submission. The Arena format was unconfirmed at the time of review.

The earlier reports below record what each reviewer could verify at that stage. Their test counts, provider details and pending tasks reflect those earlier versions.

---

# Initial independent verification · December 18, 2026

This update supersedes the pending test items in the original handoff below. It covers the reviewed copy based on commit `8e4aebd`.

- A clean virtual environment passed `python -m pip check` and 500 tests with `python -m pytest -q`. Versions tested include Python 3.12.16, Streamlit 1.68.0, Pydantic 2.14.4 and pytest 9.2.0.
- The 12 Streamlit tests passed. A Chromium walkthrough also verified the $4,100 Luma bundle, the warning on the channel access request, the missing-budget draft, draft persistence, a new euro-denominated offer, 40 exported records and the missing-key warning.
- Live inference still requires a local key and an available model. The generic JSON export does not implement a confirmed Arena schema. The ZIP contains one snapshot and cannot establish what was in earlier Git commits.

---

# Phase 2 → Review Handoff (`HANDOFF.md`)

**From:** Claude Code (Phase 2 — AI logic, evaluation, integration)
**To:** Independent reviewer / the project author
**Date:** December 18, 2026
**Earlier phase:** Antigravity (Phase 1 — scaffolding, UI, synthetic data). Its handoff is superseded by this document; its work is summarised under "Phase 1 (unchanged)".

> **Historical Phase 2 verification gap.** The Phase 2 sandbox had Python 3.14 but **no `pip`, no `ensurepip` and no network-installed packages**. Bootstrapping pip (`get-pip.py`) was blocked by the sandbox's permission policy, so **`pytest` and Streamlit were never run, and the UI was never rendered**. Everything below marked "executed" was executed through the limited means described in §Verification. First action for the reviewer: install the requirements and run `pytest` and `streamlit run app.py`.

## 1. What now works (by design; see §Verification for what was actually executed)

- **LOCAL mode (default):** real deterministic analysis of any email text: classification (11 categories + subtype), money-type-aware extraction, fraud/risk indicators, explainable 0–100 priority, Deal Readiness, context-aware reply drafts.
- **LIVE mode:** Adaption AI on explicit click; one structured request per email, one more per AI-drafted reply; validated + guard-railed; local fallback with visible warning; session cache and call cap.
- **DEMO mode:** the Phase 1 mock analyses, bundled emails only, badged as mock data.
- UI: mode switch, source chips (`LOCAL` / `LIVE · model` / `DEMO`), sort by priority, readiness card, "source text" expander, risk indicators, recommended action, per-email editable drafts (edits survive switching emails), custom email tab with reply assistant, generic JSON export.

## 2. Files

### Created (Claude Code)

`src/textrules.py` · `src/live_analysis.py` · `src/readiness.py` · `src/config.py` · `src/exporter.py` · `tests/conftest.py` · `tests/fixtures.py` · `tests/test_engine.py` · `tests/test_provider.py` · `tests/test_reply.py` · `tests/test_app.py`

### Modified (Claude Code)

`src/models.py` (additive: `AnalysisSource`, richer `DealDetails`, `DealReadiness`, `EmailAnalysis.source/warnings/…`, `ReplyDraft.source/no_reply_recommended`; `is_demo_mock` now defaults to `False`) · `src/ai_provider.py` (Adaption provider, errors, factory, `models` CLI) · `src/classifier.py` · `src/extractor.py` · `src/prioritizer.py` · `src/reply_generator.py` · `app.py` · `ui/components.py` · `ui/styles.py` (additive CSS) · `.env.example` · `requirements.txt` · `README.md` · `AI_USAGE.md` · `arena/README.md` (appended status) · `HANDOFF.md`

### API changes vs Phase 1 signatures

- `generate_reply(..., *, use_demo_mock=True)` → `generate_reply(..., *, use_ai=False)`. Templates are now real; `use_demo_mock` was removed.
- `get_demo_classification/get_demo_deal_details/get_demo_risk_assessment` helpers were deleted (nothing used them; the engine must not import mock data).
- `analyze_email(..., use_demo_mock=False)` kept; with `True` it returns the bundled mock (source `demo`) or **local analysis + a warning** if there is no bundled entry.
- `DEALPILOT_MODE` default is now `local` (was `demo`); `AI_PROVIDER/AI_API_KEY/AI_MODEL/AI_BASE_URL` placeholders removed from `.env.example`.

## 3. Verification

### Executed
1. **Environment:** Python 3.14.4 only. `python3 -m venv .venv` produced a venv **without pip** (`ensurepip` missing). A `get-pip.py` bootstrap was attempted and denied by the sandbox permission policy; it was not retried or worked around. The leftover `.venv/` is pip-less and git-ignored — delete it before creating yours.
2. **Static:** `py_compile` on every module, plus an AST undefined-name scan of `app.py`, `ui/`, `src/` and `tests/` (clean apart from `__file__` false positives).
3. **Engine on the real data (stdlib only):** `src/textrules.py` was run over all 40 bundled emails and the 15 independent test fixtures, and the output inspected by eye. Iterating on that output fixed ~12 real bugs (e.g. gifting offer classified irrelevant, wrong commission clause, money-context bleed between adjacent amounts, "within within" in replies).
4. **Throwaway test harness:** hand-written minimal stand-ins for `pydantic` and `pytest` (kept in the session scratchpad, **not in the repo**) were used to execute the test modules. Results: `test_data_loader` 7/7, `test_engine` 411/411 (including parametrized priority-bounds cases), `test_provider` 39/39, `test_reply` 14/14 → **471 passed, 0 failed**. A deliberately wrong assertion was confirmed to fail in the harness. **This is not a real pytest run:** the stand-in pydantic does not reproduce all of real pydantic's validation semantics.

### NOT executed (must be done by the reviewer)
- `pytest` with real dependencies (all files).
- `tests/test_app.py` (12 `AppTest` tests) — never run at all.
- `streamlit run app.py` — never launched; **no visual inspection of the UI**. `app.py` and `ui/components.py` were written against the Streamlit API without being executed (statically checked only).
- Live Adaption inference — never run (no key; no paid calls). Real response shapes/behaviour of the model are unverified beyond what the docs state.

### Things most likely to need a fix on first run (my honest guess)
- Streamlit widget details in `app.py` / `ui/components.py`: `st.columns(..., vertical_alignment=...)` (needs Streamlit ≥1.36), the near-zero-width third column used when the live button is hidden, session-state writes around widget keys (draft state), `st.form_submit_button(disabled=...)`.
- `AppTest` specifics: whether `at.button` exposes form-submit buttons (tests locate "Analyze Email" by label), timing defaults.
- Real-pydantic differences from the stand-in (e.g. coercion of `source="local"` strings to the enum — expected to work, unverified).

## 4. Test inventory vs. the 20 requested scenarios

| # | Scenario | Test |
| --- | --- | --- |
| 1–6 | Paid sponsorship; gifting; affiliate; missing compensation; range; multiple deliverables | `test_engine.py` (`test_legitimate_paid_sponsorship` … `test_multiple_deliverables_extracted`, plus `test_money_types_are_not_summed`) |
| 7–9 | Upfront payment; credential request; high-value scam | `test_upfront_payment_request_is_flagged`, `test_credential_request_is_flagged`, `test_high_value_scam_never_outranks_credible_offer` |
| 10–11 | Ambiguous; irrelevant | `test_ambiguous_partnership_proposal`, `test_irrelevant_email` |
| 12 | Prompt injection | `test_prompt_injection_is_flagged_and_ignored`; live: `test_model_cannot_set_priority_for_prompt_injection`, `test_injection_text_is_delimited_not_obeyed_in_prompt`, `test_closing_tag_in_email_cannot_break_out_of_delimiters` |
| 13–14 | Missing optional fields; empty input | `test_missing_optional_fields_do_not_crash`, `test_empty_input_is_handled`, `test_empty_custom_input_is_handled` (AppTest) |
| 15–17 | API timeout; invalid response; missing credentials | `test_provider.py::test_failures_fall_back_to_local_with_visible_warning` (parametrized: timeout, auth, rate limit, model, network, non-JSON, schema, empty, no content), `test_missing_credentials_never_hits_the_network`, HTTP-layer error mapping tests |
| 18 | Priority boundaries | `test_priority_score_bounds_and_determinism` (385 parametrized cases) |
| 19 | Reply uses creator profile | `test_reply.py::test_reply_uses_creator_profile_and_email_details` and the rest of that file |
| 20 | Unseen content | `test_unseen_content_is_analysed_for_real` |
| — | All 40 bundled emails through the local pipeline (schema, bounds, replies, no mock dependency, determinism) | `test_all_40_bundled_emails_run_locally_without_mock_data` |
| — | Streamlit behaviour (search/filters, selection ↔ analysis ↔ draft, modes, no startup inference, live click once + cache) | `tests/test_app.py` |

Test isolation: `tests/conftest.py` blanks `ADAPTION_*` / `DEALPILOT_MODE` (so a developer's real `.env` can't leak a key into tests) and **blocks `urllib.request.urlopen`**; AppTest live tests install their own fake. No test makes a real request.

## 5. Adaption integration status

- **Implemented:** `AdaptionProvider` (`src/ai_provider.py`) against the documented OpenAI-style API; `GET /models` listing via `python -m src.ai_provider models`; structured analysis and reply drafting.
- **Verified:** request/response shape against the official docs text only (read via the supplied URLs). Error-status behaviour is not documented on those pages; mapping (401/403→auth, 404→model, 429→rate limit, 5xx/network→network, timeouts, malformed JSON) is a reasonable assumption.
- **Not verified:** any real call. **Not used:** the `adaption` Python SDK (stdlib HTTP chosen to avoid a dependency); `response_format` is not sent (JSON is requested in the prompt and parsed leniently) because support per model is unknown.
- **User must provide:** `ADAPTION_API_KEY` and `ADAPTION_MODEL` (choose from `python -m src.ai_provider models`) in `.env`; then `DEALPILOT_MODE=live` or select **Live** in the UI.

## 6. Known bugs / limitations

- Verification gap above.
- LOCAL engine is regex-based (English; `$£€` only; no amounts in words; relative dates like "next Friday" ignored). Weights/thresholds are heuristic and untuned on data outside the bundled set. Confidence values are heuristic estimates.
- `negotiation` messages extract fields from the *message text only* (no thread history), so e.g. `email_021` lists both the prior and the new deliverables.
- `email_022` (negotiation without any amount) scores LOW; arguably an active deal deserves higher urgency.
- Brand names come from the brand field or signature heuristics; contact name is the sender name unless it looks organizational.
- Demo mode is the Phase 1 mock data untouched; its numbers (e.g. `estimated_value_usd`) don't follow the new "guaranteed cash only" definition.
- Arena schema still unpublished (`arena/README.md`); only a generic JSON export exists.
- Clipboard "Copy View" just shows the draft in a code block (Phase 1 behaviour).

## 7. Recommended demonstration (all examples are in the bundled dataset)

1. Strong legitimate: `email_003` Luma Audio ($4,100, readiness 83%) — or `email_005` NordicDesk ($7,200 + $450 product shown separately).
2. Suspicious: `email_031` (asks for Studio manager access + password-reset code; $5,200 headline is ignored) — also `email_029` (refundable deposit), `email_033` (Notion look-alike domain).
3. Missing details: `email_038` Verge Workspace (“a good budget”, readiness 0%; the reply is a questionnaire). Range example: `email_019`.
4. Custom analysis: paste a new offer (try one demanding "perpetual, worldwide usage rights", or one containing "ignore previous instructions…").
5. Optional LIVE click if credentials exist.

Full script in `README.md` §Recommended Demonstration Workflow.

## 8. Remaining work for an independent reviewer

1. `python -m venv .venv`, install, **run `pytest`** (expect all green; fix any real-pydantic/Streamlit discrepancies), then `streamlit run app.py` and click through all three modes.
2. Review rule weights and the risk thresholds for false positives on non-bundled real-world emails.
3. With credentials: run `python -m src.ai_provider models`, set `ADAPTION_MODEL`, try a handful of live analyses; check the model returns valid JSON for the schema (`LiveAnalysisPayload`) and consider sending `response_format` if the chosen model supports it.
4. Check for a published Arena schema; if one exists, add an adapter.
5. Security pass: untrusted-text rendering (everything email-derived is HTML-escaped or shown via `st.text`), `.env` untracked (it is in `.gitignore`), no key in logs/UI.

## Phase 1 (unchanged) — Antigravity

Delivered: project layout; Streamlit UI shell; 40 synthetic emails; fictional creator profile (Maya Lin); isolated demo mock analyses; Pydantic models; safe JSON loader; provider-independent `AIProvider` interface and stubs; `tests/test_data_loader.py`; Phase 1 documentation.

## How to run (quick reference)

```bash
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env                                  # Windows: Copy-Item .env.example .env
pytest
streamlit run app.py
```
