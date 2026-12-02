# Verificación y trazabilidad

> **Nota (migración a LangChain + Postgres):** esta tabla y los comandos de abajo
> describen la suite tal como quedó con el OpenAI Agents SDK + SQLite. Tras migrar
> `procurement/agent.py` a LangChain y `procurement/repository.py` a Postgres (ver
> DECISIONES.md), `tests/test_agent.py`, `tests/test_app.py` (que importa de
> `test_agent`), `tests/test_live.py` y `tests/test_orders.py`/`tests/conftest.py`
> quedaron rotos: importan tipos del SDK anterior o abren SQLite por ruta de archivo.
> `tests/test_contracts.py` y `tests/test_optimization.py` no dependen del agente ni
> del repositorio y deberían seguir pasando. Reescribir la suite para el nuevo stack
> queda pendiente a propósito.

Los escenarios T-* proceden de las tres especificaciones del cambio OpenSpec. La suite
normal no usa red: el Model controlado prueba el Runner SDK real y sus herramientas;
CP-SAT, Decimal, SQLite y Streamlit se ejecutan realmente. Los fixtures son interpretación
manual de los originales para tests y no están importados por código productivo.

| Escenario | Prueba (archivo bajo tests/) |
|---|---|
| T-QA-01 | test_contracts.py::test_originals; test_agent.py::test_runner_and_four_tools |
| T-QA-02 | test_contracts.py::test_missing_and_bad_source |
| T-QA-03 | test_contracts.py::test_originals; test_agent.py::test_runner_and_four_tools |
| T-QA-04 | test_contracts.py::test_evidence_and_references; test_agent.py::test_invalid_then_corrected |
| T-QA-05 | test_agent.py::test_semantic_uncertainties; test_explicit_weight_cannot_be_overridden |
| T-QA-06 | test_agent.py::test_semantic_uncertainties; test_false_dry_erase_confirmation |
| T-QA-07 | test_agent.py::test_semantic_uncertainties |
| T-QA-08 | test_agent.py::test_semantic_uncertainties |
| T-QA-09 | test_agent.py::test_references_and_authority; test_injected_tool_and_timeout |
| T-QA-10 | test_agent.py::test_references_and_authority |
| T-QA-11 | test_agent.py::test_invalid_then_corrected; test_safe_failures; test_injected_tool_and_timeout |
| T-QA-12 | test_orders.py::test_original_orders_and_history; test_app.py::test_app_analysis_verification_and_approval |
| T-PO-01 | test_contracts.py::test_invalid_money; test_duplicate_and_reference; test_hallucinated_numbers |
| T-PO-02 | test_contracts.py::test_stock_zero_and_null |
| T-PO-03 | test_optimization.py::test_original_reference; test_indivisible_and_infeasible |
| T-PO-04 | test_optimization.py::test_indivisible_and_infeasible |
| T-PO-05 | test_optimization.py::test_money |
| T-PO-06 | test_optimization.py::test_money |
| T-PO-07 | test_optimization.py::test_bruteforce_and_ties |
| T-PO-08 | test_optimization.py::test_solver_incomplete_and_range; test_feasible_is_not_optimal |
| T-PO-09 | test_optimization.py::test_original_reference; test_runner_real_solver |
| T-PO-10 | test_optimization.py::test_price_stock_policy_changes |
| T-PO-11 | test_optimization.py::test_original_reference; test_app.py::test_app_analysis_verification_and_approval |
| T-PO-12 | test_optimization.py::test_indivisible_and_infeasible |
| T-PO-13 | test_orders.py::test_negative_stock_and_specification |
| T-PO-14 | test_orders.py::test_negative_stock_and_specification; test_validity_negative_and_expiration |
| T-ORD-01 | test_orders.py::test_original_orders_and_history; test_app.py::test_app_analysis_verification_and_approval |
| T-ORD-02 | test_orders.py::test_original_orders_and_history |
| T-ORD-03 | test_orders.py::test_negative_stock_and_specification; test_expiry_checked_on_approval |
| T-ORD-04 | test_orders.py::test_blocked_and_independent_confirmation |
| T-ORD-05 | test_orders.py::test_blocked_and_independent_confirmation; test_tampered_order_and_human_action |
| T-ORD-06 | test_orders.py::test_atomic_idempotent_and_concurrent |
| T-ORD-07 | test_orders.py::test_atomic_idempotent_and_concurrent; test_approval_rollback |
| T-ORD-08 | test_orders.py::test_reoptimization_failure_keeps_old_invalid; test_rejection_and_source_change; test_replace_conditions_no_approvals |
| T-ORD-09 | test_orders.py::test_rejection_and_source_change |
| T-ORD-10 | test_orders.py::test_original_orders_and_history |
| T-ORD-11 | test_agent.py::test_safe_failures; test_app.py::test_app_load_and_safe_configuration_error |

## Comandos

```sh
uv sync --locked
uv run pytest
uv run ruff check .
uv run ruff format --check .
openspec validate agentic-procurement-prototype --strict
```

Con clave/modelo configurados y aceptando consumo de API:

```sh
RUN_LIVE_TESTS=1 uv run pytest tests/test_live.py -v
```

La prueba live usa únicamente fuentes originales y el agente real; compara contratos,
evidencia, exclusiones y referencia provisional, sin exigir prosa idéntica. Si se omite,
la suite sin red no demuestra calidad ni compatibilidad de un modelo concreto en una
cuenta real. No presentar esa omisión como validación live aprobada.

En el entorno restringido de desarrollo, el executor asíncrono del SDK se bloqueó dentro
del sandbox; las mismas pruebas se ejecutan fuera de él. Esto no se resuelve sustituyendo
el Runner por un mock: las pruebas controlan solo el Model, y ejecutan SDK y servicios.

## Resultado de esta implementación

Verificado el 2026-12-01: **43 pruebas aprobadas y 1 omitida** (OpenAI live, sin clave/modelo
configurados). `uv run ruff check .` y `uv run ruff format --check .` aprobados. Instalación
desde `uv.lock` en un entorno temporal limpio con Python 3.12.15, imports y cuatro tools
correctos. Los hashes SHA-256 del PDF y los cinco archivos originales no cambiaron.
OpenSpec pasó validación estricta. La prueba AppTest recorrió análisis con Model
controlado, verificación, reoptimización, aprobación y reapertura usando servicios reales.
