import asyncio
from decimal import Decimal
from itertools import product

import pytest

from procurement.agent import analyze
from procurement.models import ProcurementPolicy, line_money
from procurement.optimization import optimize, revalidate
from procurement.validation import validate_candidates
from tests.conftest import change_price
from tests.test_agent import ScriptedModel, build_script, final_from_tools


def test_money(case, candidates):
    """T-PO-05, T-PO-06: impuestos y redondeo por línea."""
    c_paper, c_markers = candidates[10:12]
    assert line_money(c_paper, 8, case.policy).gross == Decimal("1434.88")
    assert line_money(c_markers, 5, case.policy).gross == Decimal("134.52")
    b_markers = candidates[6]
    money = line_money(b_markers, 30, case.policy)
    assert (money.net, money.tax, money.gross) == (
        Decimal(210),
        Decimal("37.80"),
        Decimal("247.80"),
    )


def test_original_reference(case, candidates):
    """T-PO-03, T-PO-09, T-PO-11: referencia derivada, no lógica productiva."""
    offers = validate_candidates(case, candidates)
    result = optimize(case, offers, "test")
    assert result.optimal
    assert result.total.gross == Decimal("4577.22")
    assert result.total.net == Decimal("3879.00")
    assert result.total.tax == Decimal("698.22")
    assert result.savings_without_offer["cotizacion_proveedor_C.txt:4"] == Decimal("17.70")
    assert {a.offer_id: a.sales for a in result.allocations} == {
        "cotizacion_proveedor_B.csv:1": 120,
        "cotizacion_proveedor_C.txt:1": 8,
        "cotizacion_proveedor_B.csv:2": 30,
        "cotizacion_proveedor_B.csv:4": 20,
        "cotizacion_proveedor_C.txt:3": 40,
        "cotizacion_proveedor_C.txt:4": 50,
    }
    assert all(v == 0 for v in result.excess.values())
    revalidate(case, offers, result)
    result.allocations[0].sales += 1
    with pytest.raises(ValueError):
        revalidate(case, offers, result)


def test_indivisible_and_infeasible(case, candidates):
    """T-PO-03, T-PO-04, T-PO-12: excedentes y oferta verificada insuficiente."""
    offers = validate_candidates(case, candidates)
    for offer in offers:
        c = offer.candidate
        if c.request_id == "SOL-004" and c.supplier_id != "A":
            offer.excluded = True
    result = optimize(case, offers, "test")
    assert result.excess["SOL-004"] == 10
    assert next(a for a in result.allocations if a.request_id == "SOL-004").sales == 4
    assert optimize(case, [o for o in offers if not o.uncertainties], "test").phase1 == "INFEASIBLE"


def test_price_stock_policy_changes(case, candidates):
    """T-PO-10, T-PO-13, T-PO-14: cambios reales y exclusión."""
    offers = validate_candidates(case, candidates)
    offers[10].candidate.stock_sales = 0  # Datos ya validados tras confirmación humana.
    result = optimize(case, offers, "test")
    assert any(a.supplier_id == "A" for a in result.allocations)
    change_price(case, candidates[-1], "1000.00")
    result = optimize(case, validate_candidates(case, candidates), "test")
    assert next(a for a in result.allocations if a.request_id == "SOL-004").supplier_id == "B"
    case.policy = ProcurementPolicy(tax_rate="0")
    assert (
        optimize(case, validate_candidates(case, candidates), "test").total.gross
        != result.total.gross
    )


def test_bruteforce_and_ties(case, candidates):
    """T-PO-07: dos objetivos contra enumeración independiente pequeña."""
    case.requests = [case.requests[0]]
    case.requests[0].demand = 11
    from procurement.models import ValidatedOffer

    first = candidates[0].model_copy(deep=True)
    second = candidates[10].model_copy(deep=True)
    first.units_per_sale, first.sale_price, first.stock_sales = 6, "5.00", 5
    second.units_per_sale, second.sale_price, second.stock_sales = 11, "10.00", 5
    active = [
        ValidatedOffer(candidate=c, excluded=False, reasons=[], uncertainties=[])
        for c in [first, second]
    ]
    result = optimize(case, active, "test")
    possibilities = []
    for xs in product(range(4), repeat=2):
        quantity = sum(x * o.candidate.units_per_sale for x, o in zip(xs, active, strict=True))
        if quantity >= 11:
            cost = sum(
                line_money(o.candidate, x, case.policy).gross
                for x, o in zip(xs, active, strict=True)
            )
            possibilities.append((cost, quantity - 11))
    assert (result.total.gross, sum(result.excess.values())) == min(possibilities)
    assert result.allocations[0].offer_id == second.offer_id


def test_solver_incomplete_and_range(case, candidates, monkeypatch):
    """T-PO-08: nunca declarar óptimo un resultado incompleto."""
    from ortools.sat.python import cp_model

    offers = validate_candidates(case, candidates)
    monkeypatch.setattr(cp_model.CpSolver, "solve", lambda *args: cp_model.UNKNOWN)
    result = optimize(case, offers, "test")
    assert result.phase1 == "UNKNOWN" and not result.optimal and not result.allocations
    case.requests[0].demand = 2**61
    with pytest.raises(ValueError, match="rango"):
        optimize(case, offers, "test")


def test_runner_real_solver(case, candidates):
    """Cuatro herramientas + loop real de analyze() + CP-SAT; sin red ni totales del modelo."""
    model = ScriptedModel(
        build_script(case, candidates), lambda messages: final_from_tools(messages, candidates)
    )
    context, output = asyncio.run(analyze(case, model=model))
    assert context.result.total.gross == Decimal("4577.22")
    assert output.result_id == context.result.result_id


@pytest.mark.parametrize("incomplete_phase", [1, 2])
def test_feasible_is_not_optimal(case, candidates, monkeypatch, incomplete_phase):
    """T-PO-08: ambas fases deben demostrar optimalidad."""
    from ortools.sat.python import cp_model

    real_solve = cp_model.CpSolver.solve
    calls = []

    def solve(solver, model):
        status = real_solve(solver, model)
        calls.append(status)
        return cp_model.FEASIBLE if len(calls) == incomplete_phase else status

    monkeypatch.setattr(cp_model.CpSolver, "solve", solve)
    result = optimize(case, validate_candidates(case, candidates), "test")
    assert result.allocations and not result.optimal
