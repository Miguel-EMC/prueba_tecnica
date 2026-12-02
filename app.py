"""Interfaz local: análisis explícito, verificación y aprobación por separado."""

import asyncio
import os
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

import streamlit as st

from procurement.agent import PROMPT_VERSION, analyze, safe_error
from procurement.ingestion import case_from_bytes, load_case
from procurement.models import HumanVerification, ProcurementPolicy, utcnow
from procurement.repository import Repository
from procurement.validation import validate_candidates

ROOT = Path(__file__).resolve().parent


def currency(value):
    return f"S/ {value:,.2f}"


def show_orders(repo, revision, current):
    orders = repo.orders(revision.revision_id)
    for order in orders:
        with st.container(border=True):
            st.subheader(order.supplier.name)
            st.write(f"{order.state} · {currency(order.total.gross)}")
            st.caption(f"Orden {order.order_id} · Revisión {order.revision_id}")
            st.write(f"Contacto: {order.supplier.contact} · {order.supplier.email}")
            st.write(f"Entrega: {order.supplier.delivery} · Pago: {order.supplier.payment}")
            by_offer = {o.offer_id: o for o in order.offers}
            st.dataframe(
                [
                    {
                        "Producto": by_offer[line.offer_id].description,
                        "Presentación": by_offer[line.offer_id].presentation,
                        "Cantidad de venta": line.sales,
                        "Cantidad base": line.base_quantity,
                        "Unidad base": by_offer[line.offer_id].base_unit,
                        "Precio cotizado": by_offer[line.offer_id].sale_price,
                        "Impuesto cotizado": by_offer[line.offer_id].tax_basis,
                        "Neto": str(line.money.net),
                        "IGV": str(line.money.tax),
                        "Total": str(line.money.gross),
                    }
                    for line in order.lines
                ],
                hide_index=True,
            )
            st.write(f"Neto {currency(order.total.net)} · IGV {currency(order.total.tax)}")
            for blocker in order.blockers:
                st.warning(f"{blocker.kind}: {blocker.message}")
            st.download_button(
                "Descargar orden JSON",
                order.model_dump_json(indent=2),
                file_name=f"orden-{order.order_id}.json",
                mime="application/json",
                key=f"download-{order.order_id}",
            )
            if current and order.state in {"PROVISIONAL", "READY_FOR_APPROVAL"}:
                with st.form(f"decision-{order.order_id}"):
                    operator = st.text_input(
                        "Nombre del operador", key=f"operator-{order.order_id}"
                    )
                    note = st.text_input(
                        "Motivo del rechazo (si aplica)", key=f"note-{order.order_id}"
                    )
                    explicit = st.checkbox(
                        "Confirmo mi decisión humana sobre esta orden",
                        key=f"human-{order.order_id}",
                    )
                    approve = st.form_submit_button(
                        "Aprobar orden", disabled=order.state != "READY_FOR_APPROVAL"
                    )
                    reject = st.form_submit_button("Rechazar orden")
                    if approve or reject:
                        try:
                            if approve:
                                repo.approve(
                                    order.order_id,
                                    revision.revision_id,
                                    operator,
                                    human_action=explicit,
                                )
                            else:
                                repo.reject(
                                    order.order_id,
                                    revision.revision_id,
                                    operator,
                                    note,
                                    human_action=explicit,
                                )
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
                        except Exception as exc:
                            st.error(safe_error(exc))


def show_verifications(repo, revision, offers):
    # Incluye ofertas no seleccionadas: una negativa puede cambiar el óptimo posterior.
    uncertainties = {
        u.uncertainty_id: u for offer in offers if not offer.excluded for u in offer.uncertainties
    }
    if not uncertainties:
        st.info("No quedan incertidumbres: aprobar cada orden sigue siendo una acción separada.")
        return
    with st.expander("Verificar condiciones comerciales", expanded=True):
        selected = st.selectbox(
            "Condición pendiente",
            list(uncertainties),
            format_func=lambda key: (
                f"{uncertainties[key].kind} · {uncertainties[key].source_id} · "
                f"{uncertainties[key].offer_id or 'cotización completa'} · "
                f"{uncertainties[key].message}"
            ),
            key="condition",
        )
        u = uncertainties[selected]
        with st.form(f"verification-{selected}"):
            positive = st.radio(
                "Resultado de la comprobación", ["Confirmada", "No confirmada / negativa"]
            )
            stock = None
            valid_until = None
            if u.kind == "stock":
                candidate = next(o.candidate for o in offers if o.candidate.offer_id == u.offer_id)
                st.caption(f"Cantidad en presentaciones de venta: {candidate.presentation}")
                stock = st.number_input(
                    "Stock confirmado (presentaciones enteras)", min_value=0, value=0, step=1
                )
            if u.kind == "validity":
                day = st.date_input(
                    "Vigente hasta (fecha confirmada por la persona)",
                    value=(utcnow() + timedelta(days=1)).date(),
                )
                valid_until = datetime.combine(day, time(23, 59, 59), tzinfo=UTC)
                st.caption("Fecha UTC. Es verificación humana, no fecha extraída de la cotización.")
            operator = st.text_input("Operador que verificó")
            note = st.text_area("Evidencia o nota de la comprobación")
            submit = st.form_submit_button("Registrar verificación y reoptimizar")
            if submit:
                try:
                    source = next(s for s in revision.case.sources if s.source_id == u.source_id)
                    verification = HumanVerification(
                        uncertainty_id=selected,
                        source_sha256=source.sha256,
                        positive=positive == "Confirmada",
                        stock_sales=stock,
                        valid_until=valid_until,
                        operator=operator,
                        note=note,
                    )
                    new_id = repo.verify(revision.revision_id, verification)
                    st.session_state.pending_revision = new_id
                    st.rerun()
                except Exception as exc:
                    st.error(safe_error(exc))


def main():
    st.set_page_config(page_title="Compras verificables", page_icon="📋", layout="wide")
    st.title("Compras verificables")
    st.caption("Interpretación con IA · optimización matemática · aprobación humana")
    st.info("Solo datos ficticios. Las órdenes empiezan como preliminares y no se envían correos.")
    with st.sidebar:
        st.header("Fuentes y política")
        rate = st.text_input("IGV (%)", "18")
        uploaded = st.file_uploader(
            "Opcional: reemplazar los cinco archivos del caso",
            type=["csv", "txt"],
            accept_multiple_files=True,
        )
        st.caption("Si subes archivos, incluye los cinco con sus nombres originales.")
        st.caption("Configura OPENAI_API_KEY y OPENAI_MODEL en la terminal antes de arrancar.")
    try:
        policy = ProcurementPolicy(tax_rate=str(Decimal(rate) / 100))
        if uploaded:
            if len({f.name for f in uploaded}) != len(uploaded):
                raise ValueError("Archivos repetidos")
            case = case_from_bytes({f.name: f.getvalue() for f in uploaded}, policy)
        else:
            case = load_case(ROOT, policy)
        repo = Repository(
            os.getenv(
                "PROCUREMENT_DB",
                "postgresql+psycopg://procurement:procurement@localhost:5433/procurement",
            )
        )
        if repo.ensure_sources(case):
            st.warning("Las fuentes o la política cambiaron: el plan anterior queda histórico.")
    except (ValueError, OSError, InvalidOperation) as exc:
        st.error("Revisa los cinco archivos, sus formatos y el IGV. " + safe_error(exc))
        st.stop()
    st.subheader("1. Analizar solicitud y cotizaciones")
    st.dataframe(
        [
            {
                "Código": r.request_id,
                "Producto": r.description,
                "Especificación": ", ".join(x.text for x in r.requirements[1:]),
                "Cantidad": r.demand,
                "Unidad": r.base_unit,
            }
            for r in case.requests
        ],
        hide_index=True,
    )
    with st.expander("Fuentes originales e integridad"):
        for source in case.sources:
            st.caption(f"{source.filename} · SHA-256 {source.sha256}")
            st.code(source.content, language=None)
    if st.button("Analizar con OpenAI", type="primary"):
        execution_id = repo.start_execution(
            case, os.getenv("OPENAI_MODEL", "sin configurar"), PROMPT_VERSION
        )
        try:
            with st.spinner("Interpretando fuentes, validando y optimizando…"):
                context, output = asyncio.run(analyze(case))
                revision_id = repo.complete_execution(
                    execution_id, context.candidates, context.result, output, context.events
                )
            st.session_state.selected_revision = revision_id
            st.success(
                "Análisis terminado. Revisa evidencia, supuestos y bloqueos antes de aprobar."
            )
        except Exception as exc:
            diagnostic = safe_error(exc)
            repo.fail_execution(execution_id, diagnostic)
            st.error(diagnostic)
    history = repo.list_executions()
    with st.expander("Historial de ejecuciones"):
        st.dataframe(history, hide_index=True)
    revisions = {r["revision_id"]: r for r in history if r["revision_id"]}
    if not revisions:
        st.caption("No hay análisis guardados. Pulsa Analizar para empezar.")
        return
    if "pending_revision" in st.session_state:
        st.session_state.selected_revision = st.session_state.pop("pending_revision")
    if st.session_state.get("selected_revision") not in revisions:
        st.session_state.selected_revision = repo.current_revision_id() or next(iter(revisions))
    selected = st.selectbox(
        "Resultado guardado",
        list(revisions),
        key="selected_revision",
        format_func=lambda rid: (
            f"{revisions[rid]['created_at']} · {revisions[rid]['model']} · revisión {rid[:8]}"
        ),
    )
    revision = repo.load_revision(selected)
    current = repo.current_revision_id() == selected
    st.caption(
        "Resultado persistido: consultar o cambiar de vista no realiza una nueva llamada OpenAI."
    )
    if not current:
        st.warning("Revisión histórica/reemplazada: no permite aprobar ni verificar condiciones.")
    offers = validate_candidates(
        revision.case, revision.candidates, revision.verifications, revision.created_at
    )
    st.subheader("2. Comparar y revisar la propuesta")
    st.caption(
        f"IGV {revision.case.policy.tax_rate * 100}% · unidades enteras · reparto permitido · "
        "excedentes indivisibles · sin transporte ni valoración financiera del crédito"
    )
    st.write(f"Solver: costo {revision.result.phase1} · excedentes {revision.result.phase2}")
    if revision.result.allocations:
        st.metric("Desembolso propuesto con IGV", currency(revision.result.total.gross))
    else:
        st.warning("No hay una compra completa calculada. Revisa disponibilidad y diagnóstico.")
    selected_offers = {line.offer_id for line in revision.result.allocations}
    comparison = []
    for o in offers:
        c = o.candidate
        gross_unit = (
            Decimal(c.sale_price)
            * (1 + revision.case.policy.tax_rate if c.tax_basis == "excludes_tax" else 1)
            / c.units_per_sale
        )
        comparison.append(
            {
                "Oferta": c.offer_id,
                "Producto": c.request_id,
                "Descripción": c.description,
                "Presentación": c.presentation,
                "Precio cotizado": c.sale_price,
                "Base fiscal": c.tax_basis,
                "Bruto por unidad base (referencial)": str(gross_unit.quantize(Decimal("0.0001"))),
                "Stock presentaciones": str(c.stock_sales)
                if c.stock_sales is not None
                else "Desconocido",
                "Estado": "Excluida"
                if o.excluded
                else "Seleccionada"
                if c.offer_id in selected_offers
                else "Alternativa",
                "Motivo": "; ".join(o.reasons),
                "Pendientes": "; ".join(u.message for u in o.uncertainties),
            }
        )
    st.dataframe(comparison, hide_index=True)
    st.caption(
        "El precio por unidad es referencial; costos exactos y redondeo "
        "se calculan por línea completa."
    )
    st.write("Excedentes en unidades base:", revision.result.excess)
    if revision.result.savings_without_offer:
        st.caption(
            "Ahorro provisional frente a excluir cada oferta seleccionada por separado; "
            "las demás incertidumbres se mantienen. No sumar estos ahorros."
        )
        st.dataframe(
            [
                {
                    "Oferta": oid,
                    "Ahorro condicionado": str(value)
                    if value is not None
                    else "Sin alternativa óptima calculada",
                }
                for oid, value in revision.result.savings_without_offer.items()
            ],
            hide_index=True,
        )
    if revision.analysis:
        st.write(revision.analysis.summary)
        with st.expander("Explicaciones del agente"):
            st.dataframe([e.model_dump() for e in revision.analysis.explanations], hide_index=True)
    else:
        st.caption(
            "Reoptimización determinista tras una verificación humana; "
            "la narración previa no se reutiliza."
        )
    with st.expander("Evidencia de interpretación"):
        for o in offers:
            st.write(o.candidate.offer_id)
            st.json(o.model_dump(mode="json"))
    if current:
        show_verifications(repo, revision, offers)
    st.subheader("3. Órdenes preliminares y aprobación")
    st.caption(
        "El operador se identifica por nombre declarado. "
        "Esta demo local no implementa autenticación empresarial."
    )
    show_orders(repo, revision, current)
    with st.expander("Trazabilidad de acciones"):
        st.dataframe(repo.events(), hide_index=True)


if __name__ == "__main__":
    main()
