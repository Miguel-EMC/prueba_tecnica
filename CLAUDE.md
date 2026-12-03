# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Local Streamlit prototype ("Compras con aprobación humana") for a procurement case: an
LLM agent interprets supplier quotations against a purchase request, a CP-SAT solver
computes the cheapest compliant allocation, and a human must separately verify
uncertain conditions and approve each resulting order. Nothing here sends email or
creates an external purchase. Everything is in Spanish (code comments, docstrings,
instructions, UI) — keep new code consistent with that.

## Commands

```sh
docker compose up -d db                            # isolated Postgres container
uv sync --locked                                   # install deps (Python 3.12 pinned)
cp .env.example .env   # fill in your values; app.py loads it automatically
uv run streamlit run app.py                        # run the app

uv run pytest                                      # full suite (needs db up); no network calls
uv run ruff check .
uv run ruff format --check .
openspec validate agentic-procurement-prototype --strict

RUN_LIVE_TESTS=1 uv run pytest tests/test_live.py -v   # opt-in, actually calls OpenAI
```

`app.py` calls `load_dotenv()` on `.env` at startup (without overriding variables already
exported in the shell). `.env` is gitignored; `.env.example` is only the reference template
and is never loaded. `uv run pytest` (no arguments) requires the `db` container up
(`tests/conftest.py`'s `test_db` fixture creates/drops an isolated scratch Postgres database
per test on that same server — never the `procurement` dev database) and runs fully offline
otherwise: `test_agent.py`/`test_optimization.py`/`test_app.py` drive the real LangChain
tool-calling loop and Streamlit UI through a scripted `ChatOpenAI`-compatible double
(`tests/test_agent.py::ScriptedModel`, implements only `bind_tools`/`with_structured_output`,
which is all `analyze()` calls on a model), never a mock of the Runner/app logic itself.
Only `tests/test_live.py` (opt-in) calls real OpenAI.

## Architecture

Pipeline: `ingestion` → `agent` (LLM: product equivalence + spec compliance only) →
`validation` (deterministic field derivation + independent re-check) → `optimization`
(CP-SAT) → `repository` (Postgres persistence + human approval gate) → `app.py`
(Streamlit UI). Each stage distrusts the one before it:

- **`procurement/ingestion.py`** — classifies uploaded `.csv`/`.txt` files by **content**
  (column-keyword fingerprint), not by fixed filename: one file with
  codigo/producto/cantidad/unidad-like columns is the request, one with
  razon_social/contacto/correo-like columns is the supplier roster, everything else is
  a quotation (any count, any name). `_match_supplier()` resolves each quotation's
  `supplier_id` from the roster by content first, then filename (token-based, accent-
  insensitive); if ambiguous it raises `UnresolvedSupplierError` with candidate options,
  which `app.py` turns into an explicit `st.selectbox` — never guessed silently. The five
  original case files still work (they're just one instance of this general shape).
  Byte-for-byte originals are preserved; every parsed line keeps its original
  `start_line`/`end_line` for evidence checks later.

- **`procurement/models.py`** — all Pydantic contracts (`extra="forbid"`, no field
  defaults so OpenAI strict-schema mode can mark every property `required`).
  `OfferMatch` is the only thing the LLM produces per item: `request_id` (or `null` with
  `exclusion_reason`/`exclusion_evidence` if nothing matches) and `assessments`.
  `OfferCandidate` is the full, code-enriched record (price/stock/tax/presentation
  filled in by `derive_offer_fields`) that `optimization.py`/`repository.py`/tests have
  always used — untouched by the agent redesign. `ExcludedItem` persists a justified
  non-match. Money is `Decimal`, HALF_UP at 2dp, computed via `line_money()`.

- **`procurement/agent.py`** — one LangChain tool-calling loop (`ChatOpenAI.bind_tools`,
  manual loop, not an agent framework) with four tools: `get_procurement_context`,
  `read_quotation`, `validate_offers`, `optimize_purchase`. The agent only decides
  product equivalence and requirement compliance; `validate_offers` enriches each
  `OfferMatch` via `derive_offer_fields` before handing it to `validate_one`. Calls are
  **incremental**: `AnalysisContext.accepted`/`excluded`/`rejected` accumulate across up
  to `MAX_VALIDATE_CALLS` (6) calls, so the model only resubmits what's pending or
  rejected, never the full list. A `StructuralSourceError` (ambiguous columns — a data
  problem, not a modeling choice) is cached per source so it isn't retried uselessly.
  `optimize_purchase` takes no arguments and requires full coverage
  (`expected_pairs == resolved_pairs`) before running — there's no `validation_id` to
  race on. Model is `OPENAI_MODEL` (default `gpt-6-luna`) with `OPENAI_REASONING_EFFORT`
  (default `none`, required for tool calling on Chat Completions with reasoning models).
  `check_final()` cross-checks the model's structured output against what the tools
  actually recorded. Supplier text is explicitly treated as untrusted data, never
  instructions, in `INSTRUCTIONS`. Bounded: 180s total, 60s/request, 2 HTTP retries,
  16 turns. `safe_error()` maps SDK exceptions to messages with no secrets and no false
  success.

- **`procurement/validation.py`** — `derive_offer_fields(source, item, request)`
  computes price/stock/tax_basis/units_per_sale/evidence deterministically (CSV:
  column-keyword lookup; TXT: regex) — this is what the agent no longer has to
  generate. `check_numeric_source()` keeps the same extraction logic as an independent
  cross-check inside `validate_one()`, so a hand-built or buggy `OfferCandidate` is
  still caught regardless of how it was constructed (defense in depth, not redundant:
  `tests/conftest.py` builds candidates by hand and relies on this). `validate_one()`
  validates a single candidate (used both per-item by the agent and in a loop by
  `validate_candidates()`); `validate_candidates()` additionally checks exhaustive
  coverage (every `(source_id, item_id)` is either a candidate or a justified
  `ExcludedItem`) and applies hard domain rules the model must not talk itself out of
  (e.g. "permanente" always incompatible with "borrable en seco"; mismatched paper
  weight always incompatible). Unconfirmed stock/specification/validity becomes an
  `Uncertainty`, blocking only the orders it touches. `HumanVerification` entries
  resolve specific uncertainties by `uncertainty_id`, tied to a source's `sha256`.

- **`procurement/optimization.py`** — `optimize()` builds a two-phase integer CP-SAT
  model (OR-Tools): phase 1 minimizes total cost in cents, phase 2 (cost fixed)
  minimizes leftover surplus as a tie-break convention. `revalidate()` independently
  re-derives allocations/totals in `Decimal` afterward. `optimal` is true only when both
  phases report `OPTIMAL`. Untouched by the agent/ingestion redesign.

- **`procurement/repository.py`** — Postgres persistence via SQLAlchemy Core
  (`executions` → `revisions` [one `is_current` at a time] → `orders`, plus an
  append-only `events` log; `NullPool`, one connection per transaction, since Streamlit
  instantiates a fresh `Repository` every rerun). `start_execution()` reconciles
  `RUNNING` rows only if older than `STALE_EXECUTION_AFTER` (240s) — a fresh `RUNNING`
  row may be a legitimately concurrent session and is never touched. `verify()` and
  `replace_conditions()` always produce a brand-new revision and re-run the full
  validate → optimize → revalidate pipeline, threading `excluded_items` through
  alongside `candidates`. `approve()` is the human gate: requires `human_action=True`,
  rejects operator names resembling the agent/system, re-validates current conditions,
  and checks the order still matches what `make_orders()` would compute right now — all
  inside one transaction. Repeating an approval is idempotent.

- **`app.py`** — thin orchestrator: resolves the active case/repository, drives the
  analyze action (`st.status` progress, `asyncio.run(analyze(...))`), and wires up seven
  tabs (Documentos, Resumen, Comparación, Propuesta, Verificación, Órdenes, Historial),
  with the revision picker living in the sidebar so it persists across tabs. Accepts any
  number of `.csv`/`.txt` uploads (not a fixed five); if a quotation's supplier can't be
  resolved automatically, prompts with a `st.selectbox` before enabling analysis.
  `st.session_state.analyzing` guards against a Streamlit rerun re-entering the blocking
  `asyncio.run(analyze(...))` call mid-flight. A revision picked from the sidebar
  selectbox or the Historial table's row-selection is never assigned to
  `st.session_state.selected_revision` directly from a point in the script that runs
  after that selectbox has already been instantiated this run (Streamlit rejects that
  with `StreamlitWidgetAlreadyInstantiatedError`); both routes go through the existing
  `pending_revision` session-state key instead, consumed once at the top of `main()`
  before the sidebar widget is created. Three explicit stages: analyze → verify
  commercial conditions (per uncertainty, triggers `repo.verify` → new revision) →
  review/approve/reject each order, both requiring a typed operator name and an explicit
  checkbox.
- **`procurement/views.py`** — the actual tab/section renderers (`show_summary_tab`,
  `show_comparison_tab`, `show_proposal_tab`, `show_orders`, `show_verifications`,
  `show_history_tab`, …), split out of `app.py` to keep that orchestrator file short.
  Pure presentation over data `app.py` already loaded (plus the verify/approve/reject
  form submissions, which call straight into `procurement/repository.py`) — no OpenAI
  calls live here. `show_history_tab` filters the already-fetched execution list
  client-side (estado/fecha/texto) and lets a table row selection jump the sidebar's
  revision picker there, via the same `pending_revision` indirection.
- **`.streamlit/config.toml`** — a light, explicit professional theme (primary blue,
  white background); purely cosmetic, no behavior.

## Spec-driven workflow (OpenSpec)

`openspec/changes/agentic-procurement-prototype/` holds the proposal, design, and
per-capability specs this implementation was built from. Use the `openspec` skills (see
`/openspec`) for proposing or updating changes; don't hand-edit spec files without going
through that workflow. Note: the agent/ingestion redesign above (OfferMatch, incremental
`validate_offers`, generalized ingestion) was implemented directly per explicit user
instruction and has not yet been run through an OpenSpec change proposal — the specs
under `quotation-analysis` describe the earlier, LLM-generates-everything design and are
stale until that's done.

## Testing notes

- `tests/conftest.py` fixtures build `OfferCandidate` directly (bypassing the agent and
  `derive_offer_fields` entirely) to test validation/optimization without an LLM — the
  on-disk fixture CSV/TXT files under the repo root are real, reviewed interpretations
  of the case, not a productive parser, and should stay byte-identical to the original
  case files. `tests/test_agent.py::candidate_to_match` converts one into the `OfferMatch`
  shape the agent actually emits, for tests that drive the tool-calling loop.
- `tests/test_agent.py::ScriptedModel` is the double every non-live test that exercises
  `analyze()` uses: it implements only `bind_tools`/`with_structured_output` (everything
  `analyze()` touches on a `ChatOpenAI`), scripted as a fixed sequence of tool calls,
  and runs the real tools/`AnalysisContext`/CP-SAT/Postgres underneath — never mocked.
  `test_optimization.py` and `test_app.py` import it rather than redefining their own.
- `test_app.py` drives the real Streamlit UI via `streamlit.testing.v1.AppTest` against
  a throwaway Postgres database from the `test_db` fixture (never the dev `procurement`
  database); the human-approval step types into the real form widgets
  (`operator`/`human` checkbox), exactly as a person would — this is why it's a
  legitimate automated test and not a simulated approval: no code path writes an
  approval or verification directly to the repository bypassing those widgets.
  `monkeypatch.setenv("OPENAI_API_KEY", "")` (not `delenv`) is required there: AppTest
  re-execs `app.py` (and its `load_dotenv()` call) on every rerun, and python-dotenv
  only skips a key that's *present* in the environment, even empty — `delenv` leaves it
  absent and a real `.env` key would get reloaded, turning the test into a live call.
- `test_live.py` (`@pytest.mark.live`) is the only test that hits real OpenAI, gated by
  `RUN_LIVE_TESTS=1` plus real `OPENAI_API_KEY`.
- Numbers quoted in README (e.g. "S/ 4.577,22 provisional") are test/doc reference
  points only, not invariants — they'll shift if prices, stock, or demand change.
