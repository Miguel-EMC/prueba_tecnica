import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import update

from procurement.models import HumanVerification, ProcurementAnalysis, utcnow
from procurement.optimization import optimize
from procurement.repository import Repository, digest
from procurement.repository import orders as orders_table
from procurement.validation import validate_candidates
from tests.conftest import change_price


def record(repo, case, candidates):
    execution_id = repo.start_execution(case, "test-model", "test-prompt")
    offers = validate_candidates(case, candidates)
    result = optimize(case, offers, "validation-test")
    analysis = ProcurementAnalysis(
        validation_id=result.validation_id,
        result_id=result.result_id,
        summary="Test controlado",
        explanations=[],
    )
    return repo.complete_execution(execution_id, candidates, result, analysis, [])


@pytest.fixture
def recorded(test_db, case, candidates):
    repo = Repository(test_db)
    revision_id = record(repo, case, candidates)
    return repo, revision_id, test_db


def verify_all(repo, revision_id, supplier=None):
    while True:
        orders = repo.orders(revision_id)
        blockers = [
            u
            for order in orders
            if supplier is None or order.supplier.supplier_id == supplier
            for u in order.blockers
        ]
        if not blockers:
            return revision_id
        u = blockers[0]
        revision = repo.load_revision(revision_id)
        source = next(s for s in revision.case.sources if s.source_id == u.source_id)
        selected = next(
            (line for order in orders for line in order.lines if line.offer_id == u.offer_id), None
        )
        verification = HumanVerification(
            uncertainty_id=u.uncertainty_id,
            source_sha256=source.sha256,
            positive=True,
            stock_sales=selected.sales if u.kind == "stock" else None,
            valid_until=repo.clock() + timedelta(days=1) if u.kind == "validity" else None,
            operator="Operador de prueba",
            note="Confirmación ficticia para test",
            timestamp=repo.clock(),
        )
        revision_id = repo.verify(revision_id, verification)


def test_original_orders_and_history(recorded):
    """T-ORD-01, T-ORD-02, T-ORD-10, T-QA-12: persistencia y bloqueos locales."""
    repo, revision_id, dsn = recorded
    orders = repo.orders(revision_id)
    assert {o.supplier.supplier_id: o.total.gross for o in orders} == {
        "B": Decimal("2548.80"),
        "C": Decimal("2028.42"),
    }
    assert all(o.state == "PROVISIONAL" for o in orders)
    assert {u.kind for u in orders[0].blockers} == {"specification", "validity"}
    assert {u.kind for u in orders[1].blockers} == {"stock", "validity"}
    reopened = Repository(dsn)
    assert reopened.load_revision(revision_id) == repo.load_revision(revision_id)
    assert reopened.list_executions()[0]["model"] == "test-model"
    assert json.loads(orders[0].model_dump_json())["total"]["gross"] == "2548.80"


def test_blocked_and_independent_confirmation(recorded):
    """T-ORD-04, T-ORD-05: confirmar no aprueba, bloqueo fuera de UI."""
    repo, revision_id, _ = recorded
    order = repo.orders(revision_id)[0]
    with pytest.raises(ValueError, match="bloqueada"):
        repo.approve(order.order_id, revision_id, "Ana", human_action=True)
    new_id = verify_all(repo, revision_id, "B")
    orders = repo.orders(new_id)
    assert orders[0].state == "READY_FOR_APPROVAL"
    assert orders[1].state == "PROVISIONAL"
    with pytest.raises(ValueError, match="reemplazada"):
        repo.approve(order.order_id, revision_id, "Ana", human_action=True)
    assert not any(e["kind"] == "approval" for e in repo.events())


def test_atomic_idempotent_and_concurrent(recorded):
    """T-ORD-06, T-ORD-07: dos conexiones, clic repetido y reapertura."""
    repo, revision_id, dsn = recorded
    new_id = verify_all(repo, revision_id)
    order = repo.orders(new_id)[0]
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda _: Repository(dsn).approve(order.order_id, new_id, "Ana", human_action=True),
                range(2),
            )
        )
    assert all(o.state == "APPROVED" for o in results)
    assert len([e for e in repo.events() if e["kind"] == "approval"]) == 1
    assert Repository(dsn).orders(new_id)[0].state == "APPROVED"


def test_approval_rollback(recorded, monkeypatch):
    """T-ORD-07: no aprobación parcial si falla auditoría."""
    repo, revision_id, _ = recorded
    new_id = verify_all(repo, revision_id, "B")
    order = repo.orders(new_id)[0]
    original = repo._event

    def failing(conn, kind, *args, **kwargs):
        if kind == "approval":
            raise RuntimeError("simulated audit failure")
        return original(conn, kind, *args, **kwargs)

    monkeypatch.setattr(repo, "_event", failing)
    with pytest.raises(RuntimeError):
        repo.approve(order.order_id, new_id, "Ana", human_action=True)
    assert repo.orders(new_id)[0].state == "READY_FOR_APPROVAL"


def test_negative_stock_and_specification(recorded):
    """T-ORD-03, T-PO-13, T-PO-14: negativas recalculan, no aceptan riesgo."""
    repo, revision_id, _ = recorded
    revision = repo.load_revision(revision_id)
    source = next(s for s in revision.case.sources if s.supplier_id == "C")
    new_id = repo.verify(
        revision_id,
        HumanVerification(
            uncertainty_id=f"{source.source_id}:1:stock",
            source_sha256=source.sha256,
            positive=False,
            stock_sales=7,
            operator="Ana",
            note="Solo siete cajas disponibles",
        ),
    )
    result = repo.load_revision(new_id).result
    assert next(a for a in result.allocations if a.offer_id == f"{source.source_id}:1").sales <= 7
    assert result.total.gross != Decimal("4577.22")
    assert all(o.state == "SUPERSEDED" for o in repo.orders(revision_id))
    b_marker = next(o for o in repo.orders(new_id) if o.supplier.supplier_id == "B")
    u = next(u for u in b_marker.blockers if u.kind == "specification")
    src_b = next(s for s in revision.case.sources if s.supplier_id == "B")
    changed = repo.verify(
        new_id,
        HumanVerification(
            uncertainty_id=u.uncertainty_id,
            source_sha256=src_b.sha256,
            positive=False,
            operator="Ana",
            note="No es borrable",
        ),
    )
    assert not any(a.offer_id == u.offer_id for a in repo.load_revision(changed).result.allocations)


def test_validity_negative_and_expiration(recorded):
    """T-PO-14: vigencia negativa excluye toda la cotización."""
    repo, revision_id, _ = recorded
    source = next(s for s in repo.load_revision(revision_id).case.sources if s.supplier_id == "C")
    new_id = repo.verify(
        revision_id,
        HumanVerification(
            uncertainty_id=f"{source.source_id}:validity",
            source_sha256=source.sha256,
            positive=False,
            operator="Ana",
            note="Oferta vencida",
        ),
    )
    assert not any(a.supplier_id == "C" for a in repo.load_revision(new_id).result.allocations)


def test_expiry_checked_on_approval(recorded):
    """T-ORD-03: no aprobar una verificación que ya venció."""
    repo, revision_id, _ = recorded
    new_id = verify_all(repo, revision_id, "B")
    order = repo.orders(new_id)[0]
    tomorrow = utcnow() + timedelta(days=2)
    repo.clock = lambda: tomorrow
    with pytest.raises(ValueError, match="vigencia"):
        repo.approve(order.order_id, new_id, "Ana", human_action=True)


def test_reoptimization_failure_keeps_old_invalid(recorded, monkeypatch):
    """T-ORD-08: fallo al recalcular no reactiva órdenes anteriores."""
    repo, revision_id, _ = recorded
    revision = repo.load_revision(revision_id)
    source = next(s for s in revision.case.sources if s.supplier_id == "C")
    monkeypatch.setattr(
        "procurement.repository.optimize",
        lambda *args: (_ for _ in ()).throw(RuntimeError("solver unavailable")),
    )
    with pytest.raises(RuntimeError):
        repo.verify(
            revision_id,
            HumanVerification(
                uncertainty_id=f"{source.source_id}:1:stock",
                source_sha256=source.sha256,
                positive=False,
                stock_sales=0,
                operator="Ana",
                note="Sin stock",
            ),
        )
    assert repo.current_revision_id() is None
    assert all(o.state == "SUPERSEDED" for o in repo.orders(revision_id))


def test_rejection_and_source_change(recorded):
    """T-ORD-08, T-ORD-09: rechazo y fuente cambiada son persistentes."""
    repo, revision_id, _ = recorded
    order = repo.orders(revision_id)[0]
    repo.reject(order.order_id, revision_id, "Ana", "Revisar compra", human_action=True)
    assert repo.orders(revision_id)[0].state == "REJECTED"
    case = repo.load_revision(revision_id).case
    case.sources[0].sha256 = "changed"
    assert repo.ensure_sources(case)
    assert repo.current_revision_id() is None


def test_tampered_order_and_human_action(recorded):
    """T-ORD-05: revalidar importe aun con control visual omitido."""
    repo, revision_id, _ = recorded
    new_id = verify_all(repo, revision_id, "B")
    order = repo.orders(new_id)[0]
    with pytest.raises(ValueError, match="humana"):
        repo.approve(order.order_id, new_id, "Ana")
    order.total.gross += 1
    payload = order.model_dump_json()
    with repo.transaction() as conn:
        conn.execute(
            update(orders_table)
            .where(orders_table.c.id == order.order_id)
            .values(payload=payload, sha256=digest(payload))
        )
    with pytest.raises(ValueError, match="cálculo"):
        repo.approve(order.order_id, new_id, "Ana", human_action=True)


def test_replace_conditions_no_approvals(recorded):
    """T-ORD-08: cambiar condiciones comerciales genera otra revisión."""
    repo, revision_id, _ = recorded
    new_id = verify_all(repo, revision_id, "B")
    order = repo.orders(new_id)[0]
    repo.approve(order.order_id, new_id, "Ana", human_action=True)
    old = repo.load_revision(new_id)
    change_price(old.case, old.candidates[-1], "100.00")
    changed_id = repo.replace_conditions(
        new_id, old.case, old.candidates, "Ana", "Precio actualizado"
    )
    assert not any(o.state == "APPROVED" for o in repo.orders(changed_id))
    assert any(e["kind"] == "approval" for e in repo.events())
