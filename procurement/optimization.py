"""Optimización entera con costos por línea idénticos a los de las órdenes."""

from decimal import Decimal
from fractions import Fraction
from time import monotonic
from uuid import uuid4

import ortools
from ortools.sat.python import cp_model

from procurement.models import (
    Allocation,
    OptimizationResult,
    ProcurementCase,
    ValidatedOffer,
    line_money,
    sum_money,
)

MAX_INTEGER = 2**60


def revalidate(case: ProcurementCase, offers: list[ValidatedOffer], result: OptimizationResult):
    """Comprobación independiente en Decimal antes de persistir/aprobar."""
    available = {o.candidate.offer_id: o for o in offers}
    coverage = {r.request_id: 0 for r in case.requests}
    seen = set()
    for line in result.allocations:
        offer = available.get(line.offer_id)
        if not offer or offer.excluded or line.offer_id in seen:
            raise ValueError("Asignación duplicada, inexistente o excluida")
        seen.add(line.offer_id)
        c = offer.candidate
        if line.request_id != c.request_id or line.supplier_id != c.supplier_id:
            raise ValueError("Asignación no corresponde a oferta")
        if line.base_quantity != line.sales * c.units_per_sale:
            raise ValueError("Presentación o cantidad base inconsistente")
        if c.stock_sales is not None and line.sales > c.stock_sales:
            raise ValueError("Stock insuficiente")
        if line.money != line_money(c, line.sales, case.policy):
            raise ValueError("Importe de línea inconsistente")
        coverage[c.request_id] += line.base_quantity
    if any(coverage[r.request_id] < r.demand for r in case.requests):
        raise ValueError("Cobertura incompleta")
    expected_excess = {r.request_id: coverage[r.request_id] - r.demand for r in case.requests}
    if result.excess != expected_excess:
        raise ValueError("Excedentes inconsistentes")
    if result.total != sum_money([line.money for line in result.allocations]):
        raise ValueError("Totales inconsistentes")


def optimize(
    case: ProcurementCase,
    offers: list[ValidatedOffer],
    validation_id: str,
    *,
    time_limit: float = 5.0,
    include_savings: bool = True,
) -> OptimizationResult:
    started = monotonic()
    model = cp_model.CpModel()
    requests = {r.request_id: r for r in case.requests}
    variables, costs, active = {}, [], []
    tax_rate = Fraction(case.policy.tax_rate)
    a, b = tax_rate.numerator, tax_rate.denominator
    if len({o.candidate.offer_id for o in offers}) != len(offers):
        raise ValueError("Ofertas duplicadas")
    max_total = 0
    for validated in offers:
        if validated.excluded:
            continue
        offer = validated.candidate
        request = requests.get(offer.request_id)
        if not request or offer.base_unit != request.base_unit:
            raise ValueError("Unidad o producto inválido")
        if request.demand >= MAX_INTEGER or offer.units_per_sale >= MAX_INTEGER:
            raise ValueError("Cantidades exceden el rango entero seguro")
        if Decimal(offer.sale_price).adjusted() > 14:
            raise ValueError("Precio excede rango entero seguro")
        p = int(Decimal(offer.sale_price) * 100)
        upper = (request.demand + offer.units_per_sale - 1) // offer.units_per_sale
        if offer.stock_sales is not None:
            upper = min(upper, offer.stock_sales)
        largest_gross = int(line_money(offer, upper, case.policy).gross * 100)
        max_total += largest_gross
        if max_total >= MAX_INTEGER or 2 * p * upper * a + b >= MAX_INTEGER:
            raise ValueError("Modelo excede rango entero seguro")
        if upper * offer.units_per_sale >= MAX_INTEGER:
            raise ValueError("Conversión excede rango entero seguro")
        x = model.new_int_var(0, upper, offer.offer_id)
        variables[offer.offer_id] = x
        if offer.tax_basis == "excludes_tax":
            tax = model.new_int_var(0, largest_gross, f"tax:{offer.offer_id}")
            model.add_division_equality(tax, 2 * p * a * x + b, 2 * b)
            costs.append(p * x + tax)
        elif offer.tax_basis == "includes_tax":
            costs.append(p * x)
        else:
            raise ValueError("Base fiscal desconocida")
        active.append(validated)
    total = sum(costs)
    excess_terms = []
    for request in case.requests:
        quantity = sum(
            o.candidate.units_per_sale * variables[o.candidate.offer_id]
            for o in active
            if o.candidate.request_id == request.request_id
        )
        model.add(quantity >= request.demand)
        excess_terms.append(quantity - request.demand)
    model.minimize(total)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.001, time_limit)
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    status = solver.solve(model)
    phase1 = solver.status_name(status)
    phase2 = "NOT_RUN"
    selected = {}
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        selected = {key: solver.value(x) for key, x in variables.items()}
        if status == cp_model.OPTIMAL:
            model.add(total == solver.value(total))
            model.minimize(sum(excess_terms))
            solver.parameters.max_time_in_seconds = max(0.001, time_limit - (monotonic() - started))
            status2 = solver.solve(model)
            phase2 = solver.status_name(status2)
            if status2 in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                selected = {key: solver.value(x) for key, x in variables.items()}
    allocations = []
    coverage = {r.request_id: 0 for r in case.requests}
    for validated in active:
        c = validated.candidate
        count = selected.get(c.offer_id, 0)
        if count:
            quantity = count * c.units_per_sale
            allocations.append(
                Allocation(
                    offer_id=c.offer_id,
                    request_id=c.request_id,
                    supplier_id=c.supplier_id,
                    sales=count,
                    base_quantity=quantity,
                    money=line_money(c, count, case.policy),
                )
            )
            coverage[c.request_id] += quantity
    result = OptimizationResult(
        result_id=str(uuid4()),
        validation_id=validation_id,
        phase1=phase1,
        phase2=phase2,
        allocations=allocations,
        excess={r.request_id: coverage[r.request_id] - r.demand for r in case.requests}
        if selected
        else {},
        total=sum_money([line.money for line in allocations]),
        solver_version=ortools.__version__,
        elapsed_seconds=monotonic() - started,
    )
    if selected:
        revalidate(case, offers, result)
    if result.optimal and include_savings:
        # Contrafactual por oferta seleccionada provisional; no es un ahorro confirmado.
        for offer in active:
            oid = offer.candidate.offer_id
            if not selected.get(oid) or not offer.uncertainties:
                continue
            remaining = time_limit - (monotonic() - started)
            result.savings_without_offer[oid] = None
            if remaining < 0.01:
                continue
            alternatives = [o.model_copy(deep=True) for o in offers]
            next(o for o in alternatives if o.candidate.offer_id == oid).excluded = True
            alternative = optimize(
                case, alternatives, validation_id, time_limit=remaining, include_savings=False
            )
            if alternative.optimal:
                result.savings_without_offer[oid] = alternative.total.gross - result.total.gross
        result.elapsed_seconds = monotonic() - started
    return result
