# AI Usage Log

This document records AI agent involvement across DealPilot's development phases for transparency at OVO Hack 48 (December 2026).

## Phase 1 — Antigravity (Gemini Helium)

**Scope:** Project scaffolding, frontend design, synthetic dataset generation, Pydantic models, data loading, backend stubs, and documentation.

### Files & Components Generated

- Configuration: `requirements.txt`, `.gitignore`, `.env.example`, `.streamlit/config.toml`
- Data: `data/sample_emails.json` (40 fictional raw emails), `data/creator_profile.json` (fictional creator profile), `data/demo_analysis.json` (isolated demo-only mock analyses)
- Backend foundation: `src/models.py`, `src/data_loader.py`, `src/ai_provider.py`, `src/classifier.py`, `src/extractor.py`, `src/prioritizer.py`, `src/reply_generator.py`
- Frontend: `app.py`, `ui/styles.py`, `ui/components.py`
- Tests: `tests/test_data_loader.py`
- Docs: `README.md`, `HANDOFF.md`, `arena/README.md`, `AI_USAGE.md`

### Synthetic Data Generation

- All 40 emails and the creator profile (`Maya Lin`, `@mayalinmakes`) are entirely fictional.
- Sender domains use reserved example/invalid domains only (`.example.com`, `.example.org`, `.example.net`, `.example.invalid`).
- Raw email inputs are stored separately from demo-only mock classifications so expected labels cannot leak into the Phase 2 AI pipeline.

### Key Design Decisions

- Chose a clean light SaaS palette (`#F8FAFC` background, `#FFFFFF` cards, `#0F172A` navy text, `#0F766E` teal accent) with a prominent `DEMO MODE · MOCK DATA` badge.
- Kept AI integration strictly provider-independent (`src/ai_provider.py`) without inventing endpoints, SDKs, or model identifiers.
- Isolated mock demo data behind `load_demo_analyses()` and `is_demo_mock=True` flags.

### Limitations

- No live AI API calls or reasoning pipeline implemented in Phase 1.
- Official Arena input/output schema is not yet available (documented in `arena/README.md`).
- Local `python3-venv`/`pip` was unavailable in the Phase 1 execution environment; live Streamlit launch and `pytest` execution remain to be run in an environment with dependencies installed.

---

## Phase 2 — Claude Code (Claude Sonnet 5.5)

**Scope:** replace every Phase 1 stub with a working system, wire it into the existing Streamlit UI, add tests, and document honestly.

### What Claude Code actually did

- **Inspected Phase 1 rather than trusting it** — read all modules, the data and the handoff; found that the app could not run any real analysis (all stubs), that Phase 1 UI/logic marked placeholders as mock, and that the dashboard "value" summed estimated values with no money-type distinction.
- **Deterministic analysis engine** (`src/textrules.py`, plus thin wrappers in `classifier.py`, `extractor.py`, `readiness.py`, `prioritizer.py`): classification, money-type-aware compensation extraction, deliverables/deadlines/usage/exclusivity/payment extraction, fraud indicators, explainable priority scoring, Deal Readiness. Written by reading the 40 bundled emails and the creator profile; **no use of `data/demo_analysis.json`**.
- **Adaption AI provider** (`src/ai_provider.py`, `src/live_analysis.py`): standard-library HTTP client for the documented `/chat/completions` and `/models` endpoints (docs read at the URLs supplied in the task), typed error handling, structured-output validation, and guardrails (local fraud override, number/quote verification, locally computed priority). The model-ID is never guessed.
- **Reply generator** (`src/reply_generator.py`): context-aware templates + optional single live request; scam-safe behaviour.
- **UI wiring** (`app.py`, `ui/components.py`, `ui/styles.py`): LOCAL/LIVE/DEMO modes with visible source chips, explicit live-analysis buttons, call cap and caching, readiness card, evidence expander, per-email draft state, safe rendering of untrusted text, export button.
- **Tests and docs:** `tests/` (independent fixtures, mocked HTTP) and the README/HANDOFF/env/requirements updates.

### Where the AI's contribution should be treated with caution

- The classification/risk/scoring **rules and weights are hand-chosen heuristics** by the AI, tuned while reading the same 40 emails that are used for the demo. Agreement with the dataset is not evidence of accuracy, and **no accuracy figure is claimed**.
- Claude Code used mocked Adaption responses during Phase 2. The developer tested live inference later, as described below.
- **The sandbox could not install dependencies**, so `pytest` and Streamlit were not run in Phase 2. The engine/provider/reply tests were executed only through a throwaway, hand-written stand-in for pydantic/pytest (outside the repository). See `HANDOFF.md` §Verification. The independent review below records the subsequent pytest run.

### Limitations

- English-only, regex-driven; unusual phrasing is missed (see README "Offline limitations").
- Official Arena schema still unavailable; only a generic JSON export exists.

---

## Human Developer Contributions

I chose Track 1, set the project scope and coordinated the AI tools that wrote the application and tests. I managed the GitHub repository, set up the Python environment and configured Adaption. I ran the test suite locally, timed live analysis and drafting, and reviewed the results against the original email. After the payment correction, I checked that the app flagged the missing schedule and that the draft asked about it.

## Independent review — ChatGPT / Codex

ChatGPT helped scope Track 1 and draft the prompts for Antigravity and Claude Code. Codex inspected the GitHub snapshot and ran the actual project with pytest, Pydantic, Streamlit and Chromium. The original suite reported 481 passes and two form-test failures. The tests now submit pending values in the same interaction as the button click.

The review copy restores CORS protection, binds to loopback, tightens local file exclusions, aligns the initial inbox selection with the sort order, and requests JSON for structured Adaption calls. It improves detection of compensation ceilings, currency, conditional bonuses, gifts and payment direction. It adds 17 regression cases covering unseen examples and mocked provider outputs.

The initial independent review ended with 500 passing cases. The reviewer used simulated provider responses and had no API key.

## Live analysis follow-up

The developer ran GLM 5.2 through Adaption on the synthetic Luma Audio offer. It captured the $4,100 budget but counted an invoicing request as payment terms. ChatGPT/Codex used the reported result to reproduce the issue with a test fixture, require source evidence for payout timing, improve the drafting instructions and avoid cutting summaries mid-word. All 512 automated tests passed, including 12 new regression cases. The automated provider checks used simulated responses.

The developer then tested live analysis and drafting with Adaption GLM 5.2 on the same email. DealPilot retained the $4,100 offer, marked payment timing as missing and showed five of six readiness items complete. The editable reply asked about payment timing. This was a single example.

## Final static review

Antigravity (Helium, Medium effort) reviewed the code and documentation in a separate session without running the application. It identified edge cases in compensation extraction, creator preferences and drafted replies. ChatGPT reviewed those findings and prepared this documentation update.
