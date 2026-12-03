"""Interfaz local: análisis explícito, verificación y aprobación por separado."""

import asyncio
import logging
import os
from decimal import Decimal, InvalidOperation
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from procurement.agent import PROMPT_VERSION, analyze, safe_error
from procurement.ingestion import UnresolvedSupplierError, case_from_bytes, load_case
from procurement.models import ProcurementPolicy
from procurement.repository import Repository
from procurement.validation import validate_candidates
from procurement.views import (
    flush_toast,
    show_comparison_tab,
    show_documents_tab,
    show_history_tab,
    show_orders,
    show_proposal_tab,
    show_summary_tab,
    show_verifications,
)

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")  # no sobrescribe variables ya exportadas en el entorno
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")


def resolve_case_and_repo(rate, uploaded):
    """Construye el caso activo y la conexión al repositorio, o detiene la ejecución
    con un mensaje accionable si algo en la configuración local no es válido."""
    try:
        policy = ProcurementPolicy(tax_rate=str(Decimal(rate) / 100))
        if uploaded:
            if len({f.name for f in uploaded}) != len(uploaded):
                raise ValueError("Archivos repetidos")
            try:
                case = case_from_bytes(
                    {f.name: f.getvalue() for f in uploaded},
                    policy,
                    supplier_overrides=st.session_state.supplier_overrides,
                )
            except UnresolvedSupplierError as exc:
                st.warning(
                    f"No se pudo identificar el proveedor de `{exc.filename}` automáticamente."
                )
                choice = st.selectbox(
                    f"¿A qué proveedor registrado corresponde `{exc.filename}`?",
                    exc.options,
                    key=f"supplier-choice-{exc.filename}",
                )
                if st.button("Asignar proveedor y continuar"):
                    st.session_state.supplier_overrides[exc.filename] = choice
                    st.rerun()
                st.stop()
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
        return case, repo
    except (ValueError, OSError, InvalidOperation) as exc:
        # Estos errores son validaciones locales de datos/config (nunca de OpenAI), así
        # que mostrar el mensaje real no expone secretos y sí ayuda a corregir el archivo.
        st.error(f"Revisa las fuentes, sus formatos y el IGV. {exc}")
        st.stop()


def run_analysis(repo, case):
    """Ejecuta un análisis completo con feedback visual de progreso por etapa."""
    st.session_state.analyzing = True
    execution_id = repo.start_execution(
        case, os.getenv("OPENAI_MODEL", "sin configurar"), PROMPT_VERSION
    )
    try:
        with st.status("Interpretando cotizaciones y optimizando…", expanded=True) as status:
            st.write("Llamando al agente (equivalencia de producto y requisitos)…")
            context, output = asyncio.run(analyze(case))
            st.write("Persistiendo revisión y resultado del solver…")
            revision_id = repo.complete_execution(
                execution_id,
                list(context.accepted.values()),
                context.result,
                output,
                context.events,
                list(context.excluded.values()),
            )
            status.update(label="Análisis completo", state="complete", expanded=False)
        # pending_revision, no selected_revision directo: si ya existía un análisis
        # previo, el selectbox de la barra lateral ya reclamó ese key en este mismo
        # run y Streamlit rechazaría la asignación directa.
        st.session_state.pending_revision = revision_id
        st.session_state["_history_last_picked"] = revision_id
        st.success("Análisis terminado. Revisa las pestañas Resumen y Comparación.")
        st.rerun()
    except ValueError as exc:
        # Errores de nuestro propio dominio (evidencia, cobertura, reglas de negocio),
        # nunca de OpenAI: mostrar el mensaje real no expone secretos.
        diagnostic = str(exc)
        repo.fail_execution(execution_id, diagnostic)
        st.error(diagnostic)
    except Exception as exc:
        diagnostic = safe_error(exc)
        repo.fail_execution(execution_id, diagnostic)
        st.error(diagnostic)
    finally:
        st.session_state.analyzing = False


def main():
    st.set_page_config(page_title="Compras verificables", page_icon="📋", layout="wide")
    st.title("📋 Compras verificables")
    st.caption("Interpretación con IA · optimización matemática · aprobación humana")
    st.info("Datos ficticios. Las órdenes empiezan como preliminares; no se envían correos.")
    flush_toast()

    with st.sidebar:
        st.header("Fuentes y política")
        rate = st.text_input("IGV (%)", "18")
        uploaded = st.file_uploader(
            "Reemplazar las fuentes del caso (opcional)",
            type=["csv", "txt"],
            accept_multiple_files=True,
        )
        st.caption(
            "Sin archivos: se usan los del proyecto. Con archivos: cualquier cantidad de "
            ".csv/.txt — uno de solicitud, uno de proveedores y una o más cotizaciones, sin "
            "depender de nombres fijos."
        )
        st.caption("OPENAI_API_KEY y OPENAI_MODEL se leen de tu archivo .env.")

    st.session_state.setdefault("supplier_overrides", {})
    case, repo = resolve_case_and_repo(rate, uploaded)

    history = repo.list_executions()
    revisions = {r["revision_id"]: r for r in history if r["revision_id"]}
    if "pending_revision" in st.session_state:
        st.session_state.selected_revision = st.session_state.pop("pending_revision")

    with st.sidebar:
        if revisions:
            st.divider()
            st.header("Análisis")
            current_revision_id = repo.current_revision_id()
            if st.session_state.get("selected_revision") not in revisions:
                st.session_state.selected_revision = current_revision_id or next(iter(revisions))
            selected = st.selectbox(
                "Resultado guardado",
                list(revisions),
                key="selected_revision",
                format_func=lambda rid: f"{revisions[rid]['created_at']} · revisión {rid[:8]}",
            )
            current = current_revision_id == selected
            st.caption("✅ Vigente" if current else "📜 Histórica (no editable)")
        else:
            selected, current = None, False
            st.caption("Aún no hay análisis guardado.")

    analyzing = st.session_state.get("analyzing", False)
    tabs = st.tabs(
        [
            "📂 Documentos",
            "📈 Resumen",
            "⚖️ Comparación",
            "🧾 Propuesta",
            "✅ Verificación",
            "📦 Órdenes",
            "🕑 Historial",
        ]
    )

    with tabs[0]:
        if show_documents_tab(case, uploaded, analyzing, bool(revisions)) and not analyzing:
            # Bandera en session_state: si un rerun de Streamlit (recarga, cambio de
            # código, doble clic) relanza este bloque mientras el anterior sigue
            # bloqueado en asyncio.run(), esta segunda pasada no vuelve a llamar a
            # OpenAI ni duplica la ejecución.
            run_analysis(repo, case)

    if not revisions:
        for tab in tabs[1:]:
            with tab:
                st.info("Todavía no hay un análisis. Empieza en la pestaña **Documentos**.")
        return

    revision = repo.load_revision(selected)
    offers = validate_candidates(
        revision.case,
        revision.candidates,
        revision.excluded_items,
        revision.verifications,
        revision.created_at,
    )
    banner = (
        None
        if current
        else "📜 Revisión histórica/reemplazada: solo lectura, no permite aprobar ni verificar."
    )

    with tabs[1]:
        if banner:
            st.warning(banner)
        show_summary_tab(revision, offers)
    with tabs[2]:
        if banner:
            st.warning(banner)
        show_comparison_tab(revision, offers)
    with tabs[3]:
        if banner:
            st.warning(banner)
        show_proposal_tab(revision, offers)
    with tabs[4]:
        if current:
            show_verifications(repo, revision, offers)
        else:
            st.warning(banner)
    with tabs[5]:
        st.caption(
            "El operador se identifica por nombre declarado. "
            "Esta demo local no implementa autenticación empresarial."
        )
        show_orders(repo, revision, current)
    with tabs[6]:
        show_history_tab(repo, history)


if __name__ == "__main__":
    main()
