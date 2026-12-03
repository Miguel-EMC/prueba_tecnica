"""Snapshots y decisiones locales. Ninguna función de este módulo es una tool."""

import hashlib
import json
from contextlib import contextmanager
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    ForeignKey,
    Identity,
    Index,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.pool import NullPool

from procurement.models import (
    HumanVerification,
    OfferCandidate,
    OptimizationResult,
    ProcurementAnalysis,
    ProcurementCase,
    PurchaseOrder,
    Revision,
    sum_money,
    utcnow,
)
from procurement.optimization import optimize, revalidate
from procurement.validation import validate_candidates

# Presupuesto total de un análisis (procurement.agent.analyze) más margen de red/DB: una
# fila RUNNING más vieja que esto es de un proceso que ya no puede seguir vivo. Un valor
# menor mataría una ejecución legítima en curso; ensure_sources/start_execution nunca
# tocan filas más nuevas, así dos sesiones de Streamlit concurrentes no se invalidan entre sí.
STALE_EXECUTION_AFTER = timedelta(seconds=240)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def make_orders(revision: Revision, offers) -> list[PurchaseOrder]:
    if not revision.result.optimal:
        return []
    by_offer = {o.candidate.offer_id: o for o in offers}
    orders = []
    for supplier in revision.case.suppliers:
        lines = [
            line for line in revision.result.allocations if line.supplier_id == supplier.supplier_id
        ]
        if not lines:
            continue
        selected = [by_offer[line.offer_id] for line in lines]
        blockers = {u.uncertainty_id: u for o in selected for u in o.uncertainties}
        orders.append(
            PurchaseOrder(
                order_id=str(uuid4()),
                revision_id=revision.revision_id,
                supplier=supplier,
                lines=lines,
                offers=[o.candidate for o in selected],
                total=sum_money([line.money for line in lines]),
                blockers=list(blockers.values()),
                state="PROVISIONAL" if blockers else "READY_FOR_APPROVAL",
            )
        )
    return orders


# Esquema con SQLAlchemy Core (no ORM declarativo): cada tabla guarda un snapshot JSON
# en una columna TEXT cuya integridad se verifica con sha256, nunca columnas derivadas
# de los campos del snapshot. Mapear Revision/PurchaseOrder como entidades ORM rompería
# esa garantía (el ORM reconstruye el objeto, no conserva el texto exacto firmado).
metadata = MetaData()

executions = Table(
    "executions",
    metadata,
    Column("seq", BigInteger, Identity(), nullable=False),
    Column("id", Text, primary_key=True),
    Column("created_at", Text, nullable=False),
    Column("model", Text, nullable=False),
    Column("prompt_version", Text, nullable=False),
    Column("case_json", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("diagnostic", Text),
    Column("tool_events", Text, nullable=False, server_default="[]"),
)

revisions = Table(
    "revisions",
    metadata,
    Column("seq", BigInteger, Identity(), nullable=False),
    Column("id", Text, primary_key=True),
    Column("execution_id", Text, ForeignKey("executions.id"), nullable=False),
    Column("is_current", Boolean, nullable=False),
    Column("snapshot", Text, nullable=False),
    Column("sha256", Text, nullable=False),
    Index("one_current", "is_current", unique=True, postgresql_where=text("is_current")),
)

orders = Table(
    "orders",
    metadata,
    Column("seq", BigInteger, Identity(), nullable=False),
    Column("id", Text, primary_key=True),
    Column("revision_id", Text, ForeignKey("revisions.id"), nullable=False),
    Column("state", Text, nullable=False),
    Column("payload", Text, nullable=False),
    Column("sha256", Text, nullable=False),
)

events = Table(
    "events",
    metadata,
    Column("seq", BigInteger, Identity(), nullable=False),
    Column("id", Text, primary_key=True),
    Column("kind", Text, nullable=False),
    Column("revision_id", Text),
    Column("order_id", Text),
    Column("operator", Text, nullable=False),
    Column("timestamp", Text, nullable=False),
    Column("detail", Text, nullable=False),
    UniqueConstraint("kind", "order_id", "revision_id"),
)


class Repository:
    def __init__(self, dsn: str, *, clock=utcnow):
        # NullPool: una conexión real por transacción, igual que abrir/cerrar con
        # sqlite3/psycopg antes; evita acumular conexiones ociosas entre reruns de
        # Streamlit, que instancia un Repository nuevo en cada ejecución del script.
        self.engine = create_engine(dsn, poolclass=NullPool)
        self.clock = clock
        metadata.create_all(self.engine, checkfirst=True)

    @contextmanager
    def transaction(self):
        with self.engine.begin() as conn:
            yield conn

    def _event(self, conn, kind, revision_id=None, order_id=None, operator="system", detail=""):
        event_id = str(uuid4())
        conn.execute(
            insert(events).values(
                id=event_id,
                kind=kind,
                revision_id=revision_id,
                order_id=order_id,
                operator=operator,
                timestamp=self.clock().isoformat(),
                detail=detail,
            )
        )
        return event_id

    def _supersede(self, conn):
        # Bloquea las filas vigentes antes de tocarlas: serializa reemplazos concurrentes.
        conn.execute(select(revisions.c.id).where(revisions.c.is_current).with_for_update()).all()
        conn.execute(
            update(orders)
            .where(orders.c.revision_id.in_(select(revisions.c.id).where(revisions.c.is_current)))
            .values(state="SUPERSEDED")
        )
        conn.execute(update(revisions).where(revisions.c.is_current).values(is_current=False))

    def ensure_sources(self, case: ProcurementCase) -> bool:
        """Invalida aprobaciones nuevas al detectar fuentes o política cargadas diferentes."""
        with self.transaction() as conn:
            row = (
                conn.execute(select(revisions.c.snapshot).where(revisions.c.is_current))
                .mappings()
                .first()
            )
            if not row:
                return False
            previous = Revision.model_validate_json(row["snapshot"])
            if previous.case != case:
                self._supersede(conn)
                self._event(conn, "sources_changed", detail="Fuentes o política cargadas cambiaron")
                return True
        return False

    def start_execution(self, case: ProcurementCase, model: str, prompt_version: str) -> str:
        execution_id = str(uuid4())
        with self.transaction() as conn:
            self._supersede(conn)
            # Una fila RUNNING más vieja que STALE_EXECUTION_AFTER es de un proceso que
            # ya no puede estar vivo (se completó, falló o fue abandonado, p. ej. por un
            # rerun de Streamlit duplicado): se reconcilia. Una RUNNING más reciente puede
            # ser una ejecución legítima de otra sesión en curso: no se toca.
            cutoff = (self.clock() - STALE_EXECUTION_AFTER).isoformat()
            conn.execute(
                update(executions)
                .where(executions.c.state == "RUNNING", executions.c.created_at < cutoff)
                .values(
                    state="FAILED",
                    diagnostic="Ejecución huérfana: proceso anterior interrumpido",
                )
            )
            conn.execute(
                insert(executions).values(
                    id=execution_id,
                    created_at=self.clock().isoformat(),
                    model=model,
                    prompt_version=prompt_version,
                    case_json=case.model_dump_json(),
                    state="RUNNING",
                )
            )
            self._event(conn, "execution_started", detail=execution_id)
        return execution_id

    def fail_execution(self, execution_id: str, diagnostic: str):
        with self.transaction() as conn:
            conn.execute(
                update(executions)
                .where(executions.c.id == execution_id, executions.c.state == "RUNNING")
                .values(state="FAILED", diagnostic=diagnostic)
            )

    def complete_execution(
        self,
        execution_id: str,
        candidates: list[OfferCandidate],
        result: OptimizationResult,
        analysis: ProcurementAnalysis,
        events_log: list[dict],
        excluded_items: list | None = None,
    ):
        with self.transaction() as conn:
            row = (
                conn.execute(select(executions).where(executions.c.id == execution_id))
                .mappings()
                .first()
            )
            if not row or row["state"] != "RUNNING":
                raise ValueError("Ejecución inexistente o ya finalizada")
            latest = (
                conn.execute(select(executions.c.id).order_by(executions.c.seq.desc()).limit(1))
                .mappings()
                .first()
            )
            if latest["id"] != execution_id:
                raise ValueError("Ejecución reemplazada por otro análisis")
            case = ProcurementCase.model_validate_json(row["case_json"])
            if (
                result.result_id != analysis.result_id
                or result.validation_id != analysis.validation_id
            ):
                raise ValueError("Resultado y explicación no corresponden")
            excluded_items = excluded_items or []
            offers = validate_candidates(case, candidates, excluded_items, now=self.clock())
            revision = Revision(
                revision_id=str(uuid4()),
                execution_id=execution_id,
                case=case,
                candidates=candidates,
                excluded_items=excluded_items,
                verifications=[],
                result=result,
                analysis=analysis,
                created_at=self.clock(),
            )
            self._save_revision(conn, revision, offers)
            # Lista permitida; no persistir argumentos ni errores arbitrarios de HTTP.
            safe_events = [
                {"tool": e["tool"], "status": e["status"]}
                for e in events_log
                if e.get("tool")
                in {
                    "get_procurement_context",
                    "read_quotation",
                    "validate_offers",
                    "optimize_purchase",
                }
            ]
            conn.execute(
                update(executions)
                .where(executions.c.id == execution_id)
                .values(state="COMPLETED", tool_events=json.dumps(safe_events))
            )
            return revision.revision_id

    def _save_revision(self, conn, revision, offers):
        if revision.result.allocations:
            revalidate(revision.case, offers, revision.result)
        elif revision.result.optimal:
            raise ValueError("Una solución óptima no puede omitir la compra")
        self._supersede(conn)
        text = revision.model_dump_json()
        conn.execute(
            insert(revisions).values(
                id=revision.revision_id,
                execution_id=revision.execution_id,
                is_current=True,
                snapshot=text,
                sha256=digest(text),
            )
        )
        for order in make_orders(revision, offers):
            payload = order.model_dump_json()
            conn.execute(
                insert(orders).values(
                    id=order.order_id,
                    revision_id=revision.revision_id,
                    state=order.state,
                    payload=payload,
                    sha256=digest(payload),
                )
            )
        self._event(conn, "revision_created", revision.revision_id)

    def _load_revision(self, conn, revision_id, *, current=False):
        row = (
            conn.execute(select(revisions).where(revisions.c.id == revision_id)).mappings().first()
        )
        if not row or (current and not row["is_current"]):
            raise ValueError("Revisión inexistente o reemplazada")
        if digest(row["snapshot"]) != row["sha256"]:
            raise ValueError("Snapshot inconsistente")
        return Revision.model_validate_json(row["snapshot"])

    def load_revision(self, revision_id):
        with self.transaction() as conn:
            return self._load_revision(conn, revision_id)

    def current_revision_id(self):
        with self.transaction() as conn:
            row = (
                conn.execute(select(revisions.c.id).where(revisions.c.is_current))
                .mappings()
                .first()
            )
            return row["id"] if row else None

    def list_executions(self):
        with self.transaction() as conn:
            joined = executions.outerjoin(revisions, revisions.c.execution_id == executions.c.id)
            stmt = (
                select(
                    executions.c.id,
                    executions.c.created_at,
                    executions.c.model,
                    executions.c.state,
                    executions.c.diagnostic,
                    revisions.c.id.label("revision_id"),
                    revisions.c.is_current.label("current"),
                )
                .select_from(joined)
                .order_by(executions.c.seq.desc(), revisions.c.seq.desc())
            )
            return [dict(row) for row in conn.execute(stmt).mappings().all()]

    def orders(self, revision_id):
        with self.transaction() as conn:
            rows = (
                conn.execute(
                    select(orders).where(orders.c.revision_id == revision_id).order_by(orders.c.seq)
                )
                .mappings()
                .all()
            )
            return [self._decode_order(row) for row in rows]

    def _decode_order(self, row):
        if digest(row["payload"]) != row["sha256"]:
            raise ValueError("Contenido de orden inconsistente")
        order = PurchaseOrder.model_validate_json(row["payload"])
        order.state = row["state"]
        return order

    def verify(self, revision_id: str, verification: HumanVerification) -> str:
        with self.transaction() as conn:
            old = self._load_revision(conn, revision_id, current=True)
            source = next(
                (
                    s
                    for s in old.case.sources
                    if verification.uncertainty_id.startswith(s.source_id + ":")
                ),
                None,
            )
            if not source or source.sha256 != verification.source_sha256:
                raise ValueError("La verificación no corresponde a una fuente vigente")
            verifications = [
                v for v in old.verifications if v.uncertainty_id != verification.uncertainty_id
            ] + [verification]
            # Validar la entrada antes de aceptar el cambio y antes de invalidar el plan.
            validate_candidates(
                old.case, old.candidates, old.excluded_items, verifications, self.clock()
            )
            self._supersede(conn)
            token = self._event(
                conn,
                "verification",
                revision_id,
                operator=verification.operator,
                detail=verification.model_dump_json(),
            )
        # La revisión anterior ya no se puede aprobar aunque falle este cálculo.
        offers = validate_candidates(
            old.case, old.candidates, old.excluded_items, verifications, self.clock()
        )
        result = optimize(old.case, offers, str(uuid4()))
        revision = Revision(
            revision_id=str(uuid4()),
            execution_id=old.execution_id,
            case=old.case,
            candidates=old.candidates,
            excluded_items=old.excluded_items,
            verifications=verifications,
            result=result,
            analysis=None,
            created_at=self.clock(),
        )
        with self.transaction() as conn:
            # Evitar que una optimización lenta reemplace una acción más reciente.
            event = (
                conn.execute(select(events.c.id).order_by(events.c.seq.desc()).limit(1))
                .mappings()
                .first()
            )
            still_current = (
                conn.execute(select(revisions.c.id).where(revisions.c.is_current))
                .mappings()
                .first()
            )
            if not event or event["id"] != token or still_current:
                raise ValueError("Condiciones cambiaron durante la optimización")
            self._save_revision(conn, revision, offers)
        return revision.revision_id

    def replace_conditions(
        self, revision_id, case, candidates, operator, note, excluded_items=None
    ):
        """Cambios explícitos del operador, nunca de una tool; recalcular todo el caso."""
        if not operator.strip() or not note.strip():
            raise ValueError("Operador y motivo requeridos")
        excluded_items = excluded_items or []
        with self.transaction() as conn:
            old = self._load_revision(conn, revision_id, current=True)
            self._supersede(conn)
            token = self._event(
                conn, "conditions_changed", revision_id, operator=operator, detail=note
            )
        # No transportar confirmaciones a fuentes o políticas nuevas.
        offers = validate_candidates(case, candidates, excluded_items, now=self.clock())
        result = optimize(case, offers, str(uuid4()))
        revision = Revision(
            revision_id=str(uuid4()),
            execution_id=old.execution_id,
            case=case,
            candidates=candidates,
            excluded_items=excluded_items,
            verifications=[],
            result=result,
            analysis=None,
            created_at=self.clock(),
        )
        with self.transaction() as conn:
            latest = (
                conn.execute(select(events.c.id).order_by(events.c.seq.desc()).limit(1))
                .mappings()
                .first()
            )
            if latest["id"] != token:
                raise ValueError("Condiciones cambiaron durante la optimización")
            self._save_revision(conn, revision, offers)
        return revision.revision_id

    def approve(self, order_id, revision_id, operator, *, human_action=False):
        if (
            not human_action
            or not operator.strip()
            or operator.casefold() in {"agent", "system", "procurementagent"}
        ):
            raise ValueError("Acción humana y operador requeridos")
        with self.transaction() as conn:
            revision = self._load_revision(conn, revision_id, current=True)
            row = (
                conn.execute(
                    select(orders)
                    .where(orders.c.id == order_id, orders.c.revision_id == revision_id)
                    .with_for_update()
                )
                .mappings()
                .first()
            )
            if not row:
                raise ValueError("Orden inexistente en esta revisión")
            order = self._decode_order(row)
            if order.state == "APPROVED":
                return order  # Repetir la acción es idempotente.
            if order.state != "READY_FOR_APPROVAL" or not revision.result.optimal:
                raise ValueError("Orden bloqueada, rechazada o sin solución óptima")
            # Comprobar matemáticas de la instantánea y condiciones actuales de esta orden.
            at_creation = validate_candidates(
                revision.case,
                revision.candidates,
                revision.excluded_items,
                revision.verifications,
                revision.created_at,
            )
            revalidate(revision.case, at_creation, revision.result)
            current = validate_candidates(
                revision.case,
                revision.candidates,
                revision.excluded_items,
                revision.verifications,
                self.clock(),
            )
            selected = {line.offer_id for line in order.lines}
            if any(
                o.excluded or o.uncertainties for o in current if o.candidate.offer_id in selected
            ):
                raise ValueError("Disponibilidad, especificaciones o vigencia pendientes/vencidas")
            expected = next(
                o
                for o in make_orders(revision, current)
                if o.supplier.supplier_id == order.supplier.supplier_id
            )
            if (
                order.lines != expected.lines
                or order.total != expected.total
                or order.offers != expected.offers
                or order.supplier != expected.supplier
            ):
                raise ValueError("Orden no corresponde al cálculo vigente")
            conn.execute(
                update(orders)
                .where(orders.c.id == order_id, orders.c.state == "READY_FOR_APPROVAL")
                .values(state="APPROVED")
            )
            self._event(
                conn, "approval", revision_id, order_id, operator, "Aprobación humana explícita"
            )
            order.state = "APPROVED"
            return order

    def reject(self, order_id, revision_id, operator, note, *, human_action=False):
        if not human_action or not operator.strip() or not note.strip():
            raise ValueError("Rechazo humano requiere operador y motivo")
        with self.transaction() as conn:
            self._load_revision(conn, revision_id, current=True)
            row = (
                conn.execute(
                    select(orders)
                    .where(orders.c.id == order_id, orders.c.revision_id == revision_id)
                    .with_for_update()
                )
                .mappings()
                .first()
            )
            if not row or row["state"] not in {"PROVISIONAL", "READY_FOR_APPROVAL"}:
                raise ValueError("Orden no rechazable")
            conn.execute(update(orders).where(orders.c.id == order_id).values(state="REJECTED"))
            self._event(conn, "rejection", revision_id, order_id, operator, note)

    def events(self):
        with self.transaction() as conn:
            rows = conn.execute(select(events).order_by(events.c.seq)).mappings().all()
            return [dict(row) for row in rows]
