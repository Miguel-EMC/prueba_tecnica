# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Local Streamlit prototype ("Compras con aprobación humana") for a procurement case: an
LLM agent interprets three supplier quotations against a purchase request, a CP-SAT
solver computes the cheapest compliant allocation, and a human must separately verify
uncertain conditions and approve each resulting order. Nothing here sends email or
creates an external purchase — it's a local demo backed by SQLite. Everything is in
Spanish (code comments, docstrings, instructions, UI) — keep new code consistent with
that.

## Commands

```sh
uv sync --locked                                   # install deps (Python 3.12 pinned)
export OPENAI_API_KEY='...' OPENAI_MODEL='...'
uv run streamlit run app.py                        # run the app

uv run pytest                                      # full suite, no network calls
uv run pytest tests/test_optimization.py -v        # single file
uv run pytest tests/test_orders.py::test_atomic_idempotent_and_concurrent  # single test
uv run ruff check .
uv run ruff format --check .
openspec validate agentic-procurement-prototype --strict

RUN_LIVE_TESTS=1 uv run pytest tests/test_live.py -v   # opt-in, actually calls OpenAI
```

`data/procurement.sqlite3` is created on first run (override with `PROCUREMENT_DB`). It's
gitignored — delete it to reset state. `.env.example` is a template only; it is never
loaded automatically, so export vars in the shell.

## Architecture

Pipeline: `ingestion` → `agent` (LLM interpretation) → `validation` (independent Python
re-check) → `optimization` (CP-SAT) → `repository` (SQLite persistence + human
approval gate) → `app.py` (Streamlit UI). Each stage distrusts the one before it:

- **`procurement/ingestion.py`** — parses the five fixed, named input files
  (`solicitud_compra.csv`, `proveedores.csv`, `cotizacion_proveedor_{A,B}.csv`,
  `cotizacion_proveedor_C.txt`) into a `ProcurementCase`. Byte-for-byte originals are
  preserved; every parsed line keeps its original `start_line`/`end_line` for evidence
  checks later. Replacing files (via the Streamlit uploader) requires all five, with
  their original names.

- **`procurement/models.py`** — all Pydantic contracts (`extra="forbid"`). This is the
  single source of truth for what shapes flow between stages. `OfferCandidate` is what
  the LLM produces; `ValidatedOffer` is what Python has independently checked;
  `OptimizationResult` is what the solver produced; `Revision`/`PurchaseOrder` are what
  gets persisted. Money is `Decimal`, HALF_UP at 2dp, computed via `line_money()` —
  always go through that helper rather than re-deriving tax math.

- **`procurement/agent.py`** — one `ProcurementAgent` (OpenAI Agents SDK, Responses API)
  with exactly four function tools: `get_procurement_context`, `read_quotation`,
  `validate_offers`, `optimize_purchase`. The tools enforce their own call-order
  invariants via `AnalysisContext` (e.g. `validate_offers` fails if not every source was
  read first; `optimize_purchase` fails if given a stale `validation_id`). The agent has
  no shell, filesystem, SQL, or approval authority — supplier text is explicitly treated
  as untrusted data, never instructions, in `INSTRUCTIONS`. `check_final()` cross-checks
  the model's structured output against what the tools actually recorded before trusting
  it. A single corrected retry is allowed on `validate_offers` (`validation_errors` caps
  at 2). Network calls are bounded (180s total, 30s/request, 2 HTTP retries) and
  `safe_error()` maps SDK exceptions to messages with no secrets and no false success.

- **`procurement/validation.py`** — `validate_candidates()` is the independent
  re-verification of whatever the LLM claimed: it checks evidence quotes actually appear
  in the source lines, cross-checks prices/stock/presentation size against the raw
  CSV/text via `check_numeric_source()`, and applies a few hard domain rules the model
  must not be allowed to talk itself out of (e.g. "permanente" markers always make an
  item incompatible with "borrable en seco"; mismatched paper weight is always
  incompatible). Unconfirmed stock/specification/validity becomes an `Uncertainty`,
  which blocks only the orders it touches, not the whole case. `HumanVerification`
  entries resolve specific uncertainties by `uncertainty_id` and are tied to a source's
  `sha256` — they don't carry over if the source changes.

- **`procurement/optimization.py`** — `optimize()` builds a two-phase integer CP-SAT
  model (OR-Tools): phase 1 minimizes total cost in cents, phase 2 (holding cost fixed)
  minimizes leftover surplus across products as a tie-break convention (not an economic
  value). Everything is converted to integer cents/units to stay exact; `revalidate()`
  independently re-derives allocations/totals in `Decimal` afterward as a sanity check
  against the solver's own output. `optimal` is true only when both phases report
  `OPTIMAL`. `savings_without_offer` recomputes the counterfactual for each selected
  offer that carries an uncertainty, within the remaining time budget.

- **`procurement/repository.py`** — SQLite persistence (`executions` → `revisions`
  [one `current=1` at a time] → `orders`, plus an append-only `events` log).
  `verify()` and `replace_conditions()` always produce a brand-new revision (never
  mutate in place) and re-run the full validate → optimize → revalidate pipeline;
  `_save_revision` supersedes the previous revision transactionally. `approve()` is the
  human gate: it requires `human_action=True`, rejects operator names resembling the
  agent/system, re-validates current conditions (stock/spec/validity may have expired
  since the revision was computed), and checks the order being approved still matches
  what `make_orders()` would compute right now before flipping state — all inside one
  transaction. Repeating an approval is idempotent; rejecting or changing conditions
  never transfers a prior approval.

- **`app.py`** — thin Streamlit view over the modules above. It never talks to OpenAI,
  the solver, or SQLite except through the module functions already described. Keeps
  three explicit user-facing stages: analyze → verify commercial conditions (per
  uncertainty, triggers `repo.verify` → new revision) → review/approve/reject each order
  (`repo.approve`/`repo.reject`, both requiring a typed operator name and an explicit
  checkbox).

## Spec-driven workflow (OpenSpec)

`openspec/changes/agentic-procurement-prototype/` holds the proposal, design, and
per-capability specs (`purchase-optimization`, `purchase-orders`, `quotation-analysis`)
this implementation was built from. `TESTING.md` maps each spec scenario (`T-QA-*`,
`T-PO-*`, `T-ORD-*`) to the test(s) that cover it — update that table when scenarios or
tests move. Use the `openspec` skills (see `/openspec`) for proposing or updating
changes; don't hand-edit spec files without going through that workflow.

## Testing notes

- The non-live suite never calls OpenAI: `tests/test_agent.py` and friends inject a
  controlled `Model` into `Runner.run`, so the real Agents SDK runner and real tools
  still execute, just against a scripted model. Don't replace the Runner with a mock —
  that was deliberately rejected (see `TESTING.md`); only the `Model` is faked.
  `test_live.py` (`@pytest.mark.live`) is the only test that hits real OpenAI, gated by
  `RUN_LIVE_TESTS=1` plus real `OPENAI_API_KEY`/`OPENAI_MODEL`.
- `tests/conftest.py` fixtures mutate a loaded `ProcurementCase` in-memory (e.g.
  `change_price`) to build synthetic scenarios — the on-disk fixture CSV/TXT files
  under the repo root are real, reviewed interpretations of the case, not a productive
  parser, and should stay byte-identical to the original case files.
- Numbers quoted in README/DECISIONES (e.g. "S/ 4.577,22 provisional") are test/doc
  reference points only, not invariants — they'll shift if prices, stock, or demand
  change.
