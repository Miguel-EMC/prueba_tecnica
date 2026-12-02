from datetime import timedelta
from pathlib import Path

from streamlit.testing.v1 import AppTest

from procurement.agent import analyze as real_analyze
from procurement.repository import Repository
from tests.test_agent import ScriptedModel

APP = Path(__file__).resolve().parents[1] / "app.py"


def widget(widgets, label):
    return next(w for w in widgets if w.label == label)


def test_app_load_and_safe_configuration_error(tmp_path, monkeypatch):
    """Carga sin API y T-ORD-11: no fingir éxito al faltar credenciales."""
    monkeypatch.setenv("PROCUREMENT_DB", str(tmp_path / "ui.sqlite3"))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    app = AppTest.from_file(str(APP), default_timeout=20).run()
    assert not app.exception
    widget(app.button, "Analizar con OpenAI").click().run()
    assert not app.exception and app.error
    assert Repository(tmp_path / "ui.sqlite3").list_executions()[0]["state"] == "FAILED"


def test_app_analysis_verification_and_approval(tmp_path, monkeypatch, candidates):
    """R1–R6, T-ORD-01–09, T-QA-12: recorrido humano sobre servicios reales."""
    db = tmp_path / "ui.sqlite3"
    monkeypatch.setenv("PROCUREMENT_DB", str(db))
    monkeypatch.setenv("OPENAI_MODEL", "scripted-test")
    calls = []

    async def controlled(case):
        calls.append(1)
        return await real_analyze(case, model=ScriptedModel(candidates))

    monkeypatch.setattr("procurement.agent.analyze", controlled)
    app = AppTest.from_file(str(APP), default_timeout=30).run()
    widget(app.button, "Analizar con OpenAI").click().run()
    assert not app.exception
    repo = Repository(db)
    assert repo.current_revision_id()
    assert all(o.state == "PROVISIONAL" for o in repo.orders(repo.current_revision_id()))
    assert all(b.disabled for b in app.button if b.label == "Aprobar orden")
    app.run()
    assert len(calls) == 1  # Rerun no consume API.
    # Completar cada condición seleccionada mediante los formularios reales.
    for _ in range(10):
        revision_id = repo.current_revision_id()
        orders = repo.orders(revision_id)
        blockers = [u for o in orders for u in o.blockers]
        if not blockers:
            break
        u = blockers[0]
        app.selectbox(key="condition").set_value(u.uncertainty_id).run()
        widget(app.text_input, "Operador que verificó").set_value("Ana")
        widget(app.text_area, "Evidencia o nota de la comprobación").set_value(
            "Confirmado en demo ficticia"
        )
        if u.kind == "stock":
            sales = next(
                line.sales for o in orders for line in o.lines if line.offer_id == u.offer_id
            )
            widget(app.number_input, "Stock confirmado (presentaciones enteras)").set_value(sales)
        if u.kind == "validity":
            widget(app.date_input, "Vigente hasta (fecha confirmada por la persona)").set_value(
                (repo.clock() + timedelta(days=1)).date()
            )
        widget(app.button, "Registrar verificación y reoptimizar").click().run()
        assert not app.exception and not app.error, [e.value for e in app.error]
        assert repo.current_revision_id() != revision_id
    orders = repo.orders(repo.current_revision_id())
    assert all(o.state == "READY_FOR_APPROVAL" for o in orders)
    assert len(calls) == 1
    order = orders[0]
    app.text_input(key=f"operator-{order.order_id}").set_value("Ana")
    app.checkbox(key=f"human-{order.order_id}").check()
    widget(app.button, "Aprobar orden").click().run()
    assert not app.exception
    assert repo.orders(repo.current_revision_id())[0].state == "APPROVED"
    reopened = AppTest.from_file(str(APP), default_timeout=30).run()
    assert not reopened.exception
    assert any("APPROVED" in x.value for x in reopened.markdown)
    assert len([e for e in repo.events() if e["kind"] == "approval"]) == 1
