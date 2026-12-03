"""Componentes de presentación de la interfaz Streamlit: solo lectura/formularios,
sin lógica de negocio ni acceso a OpenAI (eso vive en app.py/procurement/agent.py)."""

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

import streamlit as st

from procurement.agent import safe_error
from procurement.models import HumanVerification, utcnow

SOLVER_LABELS = {
    "OPTIMAL": "✅ Óptimo",
    "FEASIBLE": "⚠️ Factible (no óptimo)",
    "INFEASIBLE": "❌ Sin solución",
    "UNKNOWN": "❓ Desconocido",
    "MODEL_INVALID": "❌ Modelo inválido",
}
STATE_BADGES = {
    "PROVISIONAL": "🟡 Provisional",
    "READY_FOR_APPROVAL": "🟢 Lista para aprobar",
    "APPROVED": "✅ Aprobada",
    "REJECTED": "🔴 Rechazada",
    "SUPERSEDED": "⚪ Reemplazada",
}
ASSESSMENT_LABELS = {
    "confirmed": "✅ Confirmado",
    "unconfirmed": "❔ Sin confirmar",
    "incompatible": "❌ Incompatible",
}


def currency(value):
    return f"S/ {value:,.2f}"


def supplier_name(case, supplier_id):
    return next((s.name for s in case.suppliers if s.supplier_id == supplier_id), supplier_id)


def request_description(case, request_id):
    return next((r.description for r in case.requests if r.request_id == request_id), request_id)


def queue_toast(message, icon="✅"):
    """Guarda un mensaje para mostrarlo como st.toast tras el próximo rerun: un
    st.toast llamado justo antes de st.rerun() nunca llega a pintarse."""
    st.session_state["_toast"] = (message, icon)


def flush_toast():
    if toast := st.session_state.pop("_toast", None):
        st.toast(toast[0], icon=toast[1])


def show_offer_detail(offer):
    """Resumen legible de una oferta validada: sin volcar el modelo Pydantic crudo."""
    c = offer.candidate
    cols = st.columns(4)
    cols[0].metric("Precio cotizado", f"{c.sale_price} PEN")
    cols[1].metric("Base fiscal", "Incluye IGV" if c.tax_basis == "includes_tax" else "Sin IGV")
    cols[2].metric("Stock", str(c.stock_sales) if c.stock_sales is not None else "Desconocido")
    cols[3].metric("Presentación", f"{c.units_per_sale} {c.base_unit}/venta")
    if c.assessments:
        st.caption("Evaluación de requisitos")
        st.dataframe(
            [
                {
                    "Requisito": a.requirement_id,
                    "Estado": ASSESSMENT_LABELS[a.state],
                    "Motivo": a.reason,
                }
                for a in c.assessments
            ],
            hide_index=True,
        )
    if offer.uncertainties:
        for u in offer.uncertainties:
            st.warning(f"**{u.kind}**: {u.message}")
    if offer.reasons:
        for reason in offer.reasons:
            st.error(reason)
    with st.expander("Evidencia textual citada"):
        for label, evidence in [
            ("Precio", c.price_evidence),
            ("Presentación", c.presentation_evidence),
            ("Base fiscal", c.tax_evidence),
            ("Stock", c.stock_evidence),
        ]:
            if evidence:
                st.caption(f"{label} (líneas {evidence.start_line}-{evidence.end_line})")
                st.code(evidence.quote, language=None)


def show_orders(repo, revision, current):
    orders = repo.orders(revision.revision_id)
    if not orders:
        st.info("Esta revisión no tiene órdenes: no hay una solución completa calculada.")
        return
    for order in orders:
        with st.container(border=True):
            header = st.columns([3, 2])
            header[0].subheader(order.supplier.name)
            header[1].metric(
                STATE_BADGES.get(order.state, order.state), currency(order.total.gross)
            )
            st.write(f"Estado: {order.state}")
            st.caption(f"Orden `{order.order_id[:8]}` · Revisión `{order.revision_id[:8]}`")
            info = st.columns(3)
            info[0].markdown(
                f"**Contacto**  \n{order.supplier.contact}  \n"
                f"[{order.supplier.email}](mailto:{order.supplier.email})"
            )
            info[1].markdown(f"**Entrega**  \n{order.supplier.delivery}")
            info[2].markdown(f"**Pago**  \n{order.supplier.payment}")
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
                        "Neto": str(line.money.net),
                        "IGV": str(line.money.tax),
                        "Total": str(line.money.gross),
                    }
                    for line in order.lines
                ],
                hide_index=True,
            )
            totals = st.columns(3)
            totals[0].metric("Neto", currency(order.total.net))
            totals[1].metric("IGV", currency(order.total.tax))
            totals[2].metric("Total", currency(order.total.gross))
            for blocker in order.blockers:
                st.warning(f"🔒 {blocker.kind}: {blocker.message}")
            st.download_button(
                "⬇️ Descargar orden (JSON)",
                order.model_dump_json(indent=2),
                file_name=f"orden-{order.order_id}.json",
                mime="application/json",
                key=f"download-{order.order_id}",
            )
            if current and order.state in {"PROVISIONAL", "READY_FOR_APPROVAL"}:
                with st.form(f"decision-{order.order_id}"):
                    st.caption("Decisión humana explícita — no se infiere de los datos.")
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
                    decision = st.columns(2)
                    with decision[0]:
                        approve = st.form_submit_button(
                            "Aprobar orden",
                            disabled=order.state != "READY_FOR_APPROVAL",
                            use_container_width=True,
                        )
                    with decision[1]:
                        reject = st.form_submit_button(
                            "🚫 Rechazar orden", use_container_width=True
                        )
                    if order.state != "READY_FOR_APPROVAL":
                        st.caption(
                            "Bloqueada: resuelve sus condiciones en la pestaña Verificación."
                        )
                    if approve or reject:
                        try:
                            if approve:
                                repo.approve(
                                    order.order_id,
                                    revision.revision_id,
                                    operator,
                                    human_action=explicit,
                                )
                                queue_toast(f"Orden de {order.supplier.name} aprobada.")
                            else:
                                repo.reject(
                                    order.order_id,
                                    revision.revision_id,
                                    operator,
                                    note,
                                    human_action=explicit,
                                )
                                queue_toast(f"Orden de {order.supplier.name} rechazada.", "🚫")
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
                        except Exception as exc:
                            st.error(safe_error(exc))


CONDITION_LABELS = {
    "stock": "📦 Stock",
    "validity": "📅 Vigencia",
    "specification": "📋 Especificación",
}


def show_verifications(repo, revision, offers):
    # Incluye ofertas no seleccionadas: una negativa puede cambiar el óptimo posterior.
    uncertainties = {
        u.uncertainty_id: u for offer in offers if not offer.excluded for u in offer.uncertainties
    }
    if not uncertainties:
        st.success("✅ No quedan condiciones por confirmar en esta revisión.")
        st.caption("Aprobar cada orden sigue siendo una acción humana separada.")
        return

    selected_offers = {line.offer_id for line in revision.result.allocations}
    candidates_by_offer = {o.candidate.offer_id: o.candidate for o in offers}

    def in_proposal(u):
        return u.offer_id in selected_offers

    # Primero las que bloquean la propuesta ganadora: son las que de verdad importan.
    ordered = sorted(uncertainties, key=lambda k: not in_proposal(uncertainties[k]))

    def describe(u):
        c = candidates_by_offer.get(u.offer_id)
        if not c:
            return "Cotización completa", "—"
        return (
            request_description(revision.case, c.request_id),
            supplier_name(revision.case, c.supplier_id),
        )

    st.write(f"**{len(uncertainties)} condición(es) comercial(es) pendiente(s) de confirmar.**")
    st.caption(
        "🟢 marca las que pertenecen a la cotización que hoy ganaría la propuesta de compra: "
        "confírmalas primero, son las que de verdad cambian lo que se va a comprar."
    )
    rows = []
    for key in ordered:
        u = uncertainties[key]
        producto, proveedor = describe(u)
        saving = revision.result.savings_without_offer.get(u.offer_id) if u.offer_id else None
        rows.append(
            {
                "Estado": "🟢 En la propuesta actual" if in_proposal(u) else "⚪ Alternativa",
                "Producto": producto,
                "Proveedor": proveedor,
                "Condición": CONDITION_LABELS.get(u.kind, u.kind),
                "Detalle": u.message,
                "Ahorro si se confirma": currency(saving) if saving else "—",
            }
        )
    st.dataframe(rows, hide_index=True, use_container_width=True)

    selected = st.selectbox(
        "Condición a confirmar",
        ordered,
        format_func=lambda key: (
            f"{'🟢 ' if in_proposal(uncertainties[key]) else '⚪ '}"
            f"{describe(uncertainties[key])[0]} · {describe(uncertainties[key])[1]} · "
            f"{CONDITION_LABELS.get(uncertainties[key].kind, uncertainties[key].kind)} · "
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
        submit = st.form_submit_button("Registrar verificación y reoptimizar", type="primary")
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
                queue_toast("Verificación registrada: se recalculó una nueva revisión.", "🔄")
                st.rerun()
            except Exception as exc:
                st.error(safe_error(exc))


def show_documents_tab(case, uploaded, analyzing, has_revisions):
    st.caption(
        f"{len(case.sources)} archivo(s) de {'tu carga' if uploaded else 'este proyecto'}: "
        + ", ".join(f"`{s.filename}`" for s in case.sources)
    )
    clicked = st.button("Analizar con OpenAI", type="primary", disabled=analyzing)
    if not has_revisions and not analyzing:
        st.info(
            "Aún no hay un análisis para este caso. Pulsa **Analizar con OpenAI** para "
            "interpretar las cotizaciones y calcular una propuesta de compra."
        )
    return clicked


def show_summary_tab(revision, offers):
    accepted = sum(1 for o in offers if not o.excluded)
    excluded = len(offers) - accepted + len(revision.excluded_items)
    pending = len({u.uncertainty_id for o in offers if not o.excluded for u in o.uncertainties})
    cols = st.columns(4)
    cols[0].metric(
        "Desembolso propuesto",
        currency(revision.result.total.gross) if revision.result.allocations else "—",
    )
    cols[1].metric("Ofertas aceptadas", accepted)
    cols[2].metric("Excluidas / sin equivalencia", excluded)
    cols[3].metric("Condiciones por confirmar", pending)
    st.write(
        f"Solver: costo {SOLVER_LABELS.get(revision.result.phase1, revision.result.phase1)} · "
        f"excedentes {SOLVER_LABELS.get(revision.result.phase2, revision.result.phase2)}"
    )
    if not revision.result.allocations:
        st.warning("No hay una compra completa calculada. Revisa disponibilidad y diagnóstico.")
    if revision.analysis:
        st.info(revision.analysis.summary)
        if revision.analysis.explanations:
            by_offer = {o.candidate.offer_id: o.candidate for o in offers}
            with st.expander("Explicación por oferta aceptada"):
                st.dataframe(
                    [
                        {
                            "Proveedor": supplier_name(
                                revision.case, by_offer[e.offer_id].supplier_id
                            )
                            if e.offer_id in by_offer
                            else e.offer_id,
                            "Producto": by_offer[e.offer_id].description
                            if e.offer_id in by_offer
                            else "",
                            "Explicación": e.explanation,
                        }
                        for e in revision.analysis.explanations
                    ],
                    hide_index=True,
                )
    else:
        st.caption(
            "Reoptimización determinista tras una verificación humana; "
            "la narración del agente de la ejecución original no se reutiliza."
        )


def show_comparison_tab(revision, offers):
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
                "Estado": "🔴 Excluida"
                if o.excluded
                else "🟢 Seleccionada"
                if c.offer_id in selected_offers
                else "⚪ Alternativa",
                "Proveedor": supplier_name(revision.case, c.supplier_id),
                "Producto solicitado": request_description(revision.case, c.request_id),
                "Descripción cotizada": c.description,
                "Precio": f"{c.sale_price} "
                f"({'c/IGV' if c.tax_basis == 'includes_tax' else 's/IGV'})",
                "Precio/unidad base (ref.)": str(gross_unit.quantize(Decimal("0.0001"))),
                "Stock": str(c.stock_sales) if c.stock_sales is not None else "Desconocido",
                "Motivo / pendiente": "; ".join(o.reasons)
                or "; ".join(u.message for u in o.uncertainties),
                "ID técnico": c.offer_id,
            }
        )
    st.dataframe(comparison, hide_index=True)
    st.caption("El precio por unidad base es referencial; el costo exacto se calcula por línea.")
    if revision.excluded_items:
        with st.expander(f"Artículos sin producto equivalente ({len(revision.excluded_items)})"):
            st.dataframe(
                [
                    {
                        "Fuente": e.source_id,
                        "Artículo": e.item_id,
                        "Motivo": e.reason,
                        "Evidencia": e.evidence.quote,
                    }
                    for e in revision.excluded_items
                ],
                hide_index=True,
            )
    st.divider()
    st.caption("Evidencia y detalle de cada oferta comparada:")
    for o in offers:
        c = o.candidate
        label = (
            f"{'🔴' if o.excluded else '🟢' if c.offer_id in selected_offers else '⚪'} "
            f"{supplier_name(revision.case, c.supplier_id)} — {c.description[:60]}"
        )
        with st.expander(label):
            show_offer_detail(o)


def show_proposal_tab(revision, offers):
    cols = st.columns(3)
    cols[0].metric("Neto", currency(revision.result.total.net))
    cols[1].metric("IGV", currency(revision.result.total.tax))
    cols[2].metric("Total con IGV", currency(revision.result.total.gross))
    st.caption(
        f"IGV {revision.case.policy.tax_rate * 100}% · unidades enteras · reparto permitido · "
        "excedentes indivisibles · sin transporte ni valoración financiera del crédito"
    )
    explanations = {
        e.offer_id: e.explanation
        for e in (revision.analysis.explanations if revision.analysis else [])
    }
    savings = revision.result.savings_without_offer
    by_offer_id = {o.candidate.offer_id: o for o in offers}
    if not revision.result.allocations:
        st.warning("No hay una compra completa calculada todavía para esta revisión.")
    for request in revision.case.requests:
        allocations = [a for a in revision.result.allocations if a.request_id == request.request_id]
        with st.container(border=True):
            st.markdown(f"#### {request.description}")
            st.caption(f"Demanda: {request.demand} {request.base_unit}")
            if not allocations:
                st.warning("Sin asignación en esta propuesta.")
                continue
            for a in allocations:
                row = st.columns([2, 2, 2, 3])
                row[0].write(f"**{supplier_name(revision.case, a.supplier_id)}**")
                row[1].write(f"{a.sales} venta(s) · {a.base_quantity} {request.base_unit}")
                row[2].write(f"**{currency(a.money.gross)}**")
                saving = savings.get(a.offer_id)
                row[3].write(
                    f"💰 Ahorro condicionado si se excluye: {currency(saving)}"
                    if saving is not None
                    else ""
                )
                reason = explanations.get(a.offer_id)
                uncertainty_msgs = (
                    "; ".join(u.message for u in by_offer_id[a.offer_id].uncertainties)
                    if a.offer_id in by_offer_id
                    else ""
                )
                if reason:
                    st.caption(f"Por qué este proveedor: {reason}")
                if uncertainty_msgs:
                    st.caption(f"⏳ Pendiente de confirmar: {uncertainty_msgs}")
            excess = revision.result.excess.get(request.request_id, 0)
            if excess:
                st.caption(
                    f"Excedente: {excess} {request.base_unit} (desempate, no es desperdicio real)"
                )
    st.caption(
        "El «ahorro condicionado» compara excluir cada oferta seleccionada por separado, "
        "manteniendo las demás incertidumbres; no sumar estos importes entre sí."
    )


def show_history_tab(repo, history):
    st.caption("Historial real desde PostgreSQL: consultarlo nunca vuelve a llamar a OpenAI.")
    if not history:
        st.info("Todavía no se ha ejecutado ningún análisis.")
        return
    states = sorted({h["state"] for h in history})
    filters = st.columns([2, 2, 3])
    chosen_states = filters[0].multiselect("Estado", states, default=states)
    dates = [datetime.fromisoformat(h["created_at"]).date() for h in history]
    date_range = filters[1].date_input(
        "Rango de fechas",
        value=(min(dates), max(dates)),
        min_value=min(dates),
        max_value=max(dates),
    )
    query = filters[2].text_input(
        "Buscar en modelo o diagnóstico", placeholder="p. ej. gpt, FAILED…"
    )
    filtered = [h for h in history if h["state"] in chosen_states]
    if isinstance(date_range, tuple) and len(date_range) == 2:
        start, end = date_range
        filtered = [
            h for h in filtered if start <= datetime.fromisoformat(h["created_at"]).date() <= end
        ]
    if query:
        q = query.casefold()
        filtered = [
            h
            for h in filtered
            if q in (h["model"] or "").casefold() or q in (h["diagnostic"] or "").casefold()
        ]
    st.caption(f"{len(filtered)} de {len(history)} ejecución(es)")
    rows = [
        {
            "Fecha": h["created_at"],
            "Modelo": h["model"],
            "Estado": h["state"],
            "Revisión": (h["revision_id"] or "")[:8],
            "Análisis": "✅ Vigente"
            if h["current"]
            else ("📜 Histórica" if h["revision_id"] else "—"),
            "Diagnóstico": h["diagnostic"] or "",
        }
        for h in filtered
    ]
    event = st.dataframe(
        rows, hide_index=True, on_select="rerun", selection_mode="single-row", key="history_table"
    )
    if event.selection.rows:
        picked = filtered[event.selection.rows[0]]
        rid = picked["revision_id"]
        # st.dataframe conserva la selección en cada rerun posterior, también los que
        # no vinieron de este clic (p. ej. el selector de la barra lateral); comparamos
        # contra la última fila que ESTA tabla ya sincronizó, no contra la revisión
        # activa, para no pelear con una elección hecha por otro control.
        if rid and rid != st.session_state.get("_history_last_picked"):
            st.session_state["_history_last_picked"] = rid
            # No asignar directo a st.session_state.selected_revision: ese key ya
            # pertenece al selectbox de la barra lateral, instanciado antes en este
            # mismo run — Streamlit lo rechaza con StreamlitWidgetAlreadyInstantiatedError.
            # Igual que en show_verifications, se deja en pending_revision para que
            # main() lo traslade ANTES de crear ese widget en el próximo rerun.
            st.session_state.pending_revision = rid
            st.rerun()
    st.caption("Selecciona una fila con revisión para abrirla en las demás pestañas.")
    with st.expander("Trazabilidad de acciones (eventos)"):
        st.dataframe(repo.events(), hide_index=True)
