"""Validaciones del dominio independientes del agente y la interfaz."""

import csv
import io
import re
from datetime import datetime
from decimal import Decimal

from procurement.models import (
    Evidence,
    HumanVerification,
    OfferCandidate,
    ProcurementCase,
    Uncertainty,
    ValidatedOffer,
    utcnow,
)


def check_evidence(source, evidence: Evidence | None, *, required=True):
    if evidence is None:
        if required:
            raise ValueError("Falta evidencia")
        return
    lines = source.content.splitlines()
    if evidence.end_line > len(lines) or evidence.quote not in "\n".join(
        lines[evidence.start_line - 1 : evidence.end_line]
    ):
        raise ValueError(f"{source.source_id}: evidencia inexistente")


def check_numeric_source(source, item, candidate):
    """Comprueba cifras originales sin elegir productos ni resolver equivalencias."""
    if source.filename.endswith(".csv"):
        delimiter = csv.Sniffer().sniff(source.content.splitlines()[0], delimiters=",;").delimiter
        row = list(csv.DictReader(io.StringIO(source.content), delimiter=delimiter))[
            int(item.item_id) - 1
        ]
        price_columns = [key for key in row if "precio" in key.casefold()]
        stock_columns = [key for key in row if key.casefold() in {"stock", "disponible"}]
        if len(price_columns) != 1 or len(stock_columns) != 1:
            raise ValueError("Columnas monetarias o de disponibilidad ambiguas")
        if Decimal(row[price_columns[0]].replace(",", ".")) != Decimal(candidate.sale_price):
            raise ValueError("Precio interpretado no coincide con la fuente")
        if candidate.stock_sales != int(row[stock_columns[0]]):
            raise ValueError("Stock interpretado no coincide con la fuente")
        column = price_columns[0].casefold()
        expected_tax = (
            "excludes_tax"
            if "sin_igv" in column
            else ("includes_tax" if "inc_igv" in column else None)
        )
        if expected_tax is None or candidate.tax_basis != expected_tax:
            raise ValueError("Base fiscal no coincide con la cabecera")
        presentation = row.get("unidad_venta", row.get("presentacion", ""))
    else:
        prices = re.findall(r"S/\s*(\d+(?:[.,]\d{1,2})?)", item.text)
        if len(prices) != 1 or Decimal(prices[0].replace(",", ".")) != Decimal(
            candidate.sale_price
        ):
            raise ValueError("Precio interpretado no coincide con el importe cotizado")
        stocks = re.findall(r"(?:quedan|stock\s*[:=]?)\s*(\d+)", item.text, flags=re.I)
        expected_stock = int(stocks[0]) if len(stocks) == 1 else None
        if candidate.stock_sales != expected_stock:
            raise ValueError("Stock no informado o diferente del texto original")
        if "no incluyen IGV" in source.content and candidate.tax_basis != "excludes_tax":
            raise ValueError("Base fiscal contradice la cotización")
        presentation = item.text
    normalized = presentation.casefold()
    if candidate.base_unit == "kg":
        sizes = re.findall(r"(\d+)\s*kg", normalized)
        size = int(sizes[0]) if sizes else 1 if "kilo" in normalized else None
    elif "docena" in normalized:
        size = 12
    else:
        sizes = re.findall(r"(?:caja|paquete)\s*(?:x|de)\s*(\d+)", normalized)
        size = (
            int(sizes[0])
            if sizes
            else 1
            if any(word in normalized for word in ("unidad", "resma", "paquete", "c/u"))
            else None
        )
    if size != candidate.units_per_sale:
        raise ValueError("Contenido de presentación no coincide o requiere aclaración")


def validate_candidates(
    case: ProcurementCase,
    candidates: list[OfferCandidate],
    verifications: list[HumanVerification] | None = None,
    now: datetime | None = None,
) -> list[ValidatedOffer]:
    now = now or utcnow()
    sources = {s.source_id: s for s in case.sources if s.items}
    requests = {r.request_id: r for r in case.requests}
    expected = {(s.source_id, i.item_id) for s in sources.values() for i in s.items}
    actual = [(c.source_id, c.item_id) for c in candidates]
    if len(actual) != len(set(actual)) or set(actual) != expected:
        raise ValueError("Cobertura incompleta o artículos duplicados")
    confirmations = {v.uncertainty_id: v for v in verifications or []}
    allowed_confirmations = set()
    validated = []
    for original in candidates:
        candidate = original.model_copy(deep=True)
        source = sources[candidate.source_id]
        if candidate.supplier_id != source.supplier_id or candidate.request_id not in requests:
            raise ValueError(f"{candidate.offer_id}: referencia de proveedor/producto inválida")
        request = requests[candidate.request_id]
        if candidate.base_unit != request.base_unit:
            raise ValueError(f"{candidate.offer_id}: unidad base no convertible")
        item = next(i for i in source.items if i.item_id == candidate.item_id)
        check_numeric_source(source, item, candidate)
        check_evidence(source, candidate.price_evidence)
        check_evidence(source, candidate.presentation_evidence)
        if not (
            candidate.price_evidence.start_line <= item.end_line
            and candidate.price_evidence.end_line >= item.start_line
        ):
            raise ValueError("Precio debe referenciar el artículo correspondiente")
        check_evidence(source, candidate.tax_evidence)
        if candidate.tax_basis == "unknown":
            raise ValueError("Base fiscal desconocida")
        if candidate.stock_sales is not None:
            check_evidence(source, candidate.stock_evidence)
        assessment_ids = [a.requirement_id for a in candidate.assessments]
        if len(set(assessment_ids)) != len(assessment_ids) or set(assessment_ids) != {
            r.requirement_id for r in request.requirements
        }:
            raise ValueError("Evaluación incompleta o duplicada de especificaciones")
        reasons = []
        uncertainties = []

        def uncertainty(
            key, kind, message, requirement_id=None, source=source, candidate=candidate
        ):
            return Uncertainty(
                uncertainty_id=key,
                kind=kind,
                source_id=source.source_id,
                offer_id=None if kind == "validity" else candidate.offer_id,
                requirement_id=requirement_id,
                message=message,
            )

        def confirmation(key, source=source):
            allowed_confirmations.add(key)
            value = confirmations.get(key)
            if value and value.source_sha256 != source.sha256:
                return None  # Una confirmación no se transfiere a otra versión de fuente.
            if value and value.timestamp > now:
                raise ValueError("Verificación humana con fecha futura")
            return value

        for assessment in candidate.assessments:
            check_evidence(source, assessment.evidence, required=assessment.state != "unconfirmed")
            requirement = next(
                r for r in request.requirements if r.requirement_id == assessment.requirement_id
            )
            requested_weight = re.search(r"(\d+)\s*g(?:/|r|\b)", requirement.text, re.I)
            offered_weight = re.search(r"(\d+)\s*g(?:/|r|\b)", item.text, re.I)
            if requested_weight and offered_weight and requested_weight[1] != offered_weight[1]:
                assessment.state = "incompatible"
                assessment.reason = "Gramaje explícito diferente del solicitado"
            # La ausencia de esta característica crítica nunca puede confirmarse por similitud.
            if "borrable en seco" in requirement.text.casefold():
                quote = assessment.evidence.quote.casefold() if assessment.evidence else ""
                if "permanente" in item.text.casefold():
                    assessment.state = "incompatible"
                    assessment.reason = "Permanente contradice borrable en seco"
                elif "borrable en seco" not in quote:
                    assessment.state = "unconfirmed"
                    assessment.reason = "No existe confirmación explícita de borrado en seco"
            key = f"{candidate.offer_id}:spec:{assessment.requirement_id}"
            verified = confirmation(key)
            if assessment.state == "incompatible" or (verified and not verified.positive):
                reasons.append(assessment.reason if not verified else verified.note)
            elif assessment.state == "unconfirmed" and not (verified and verified.positive):
                uncertainties.append(
                    uncertainty(key, "specification", requirement.text, assessment.requirement_id)
                )
        key = f"{candidate.offer_id}:stock"
        verified = confirmation(key)
        if verified:
            if verified.stock_sales is None:
                raise ValueError("Confirmar stock requiere cantidad entera en unidades de venta")
            candidate.stock_sales = verified.stock_sales
        elif candidate.stock_sales is None:
            uncertainties.append(uncertainty(key, "stock", "Disponibilidad por confirmar"))
        key = f"{source.source_id}:validity"
        verified = confirmation(key)
        if verified and not verified.positive:
            reasons.append("Cotización no vigente según verificación humana")
        elif verified and verified.valid_until:
            if verified.valid_until <= now:
                reasons.append("Verificación de vigencia vencida")
        elif verified:
            raise ValueError("Confirmar vigencia requiere fecha límite con zona horaria")
        elif candidate.valid_until:
            check_evidence(source, candidate.validity_evidence)
            if candidate.valid_until not in candidate.validity_evidence.quote:
                raise ValueError("Fecha de vigencia no aparece literalmente en evidencia")
            expiry = datetime.fromisoformat(candidate.valid_until)
            if expiry.tzinfo is None:
                raise ValueError("Vigencia requiere zona horaria")
            if expiry <= now:
                reasons.append("Cotización vencida")
        else:
            check_evidence(source, candidate.validity_evidence, required=False)
            uncertainties.append(uncertainty(key, "validity", "Vigencia por confirmar"))
        validated.append(
            ValidatedOffer(
                candidate=candidate,
                excluded=bool(reasons),
                reasons=reasons,
                uncertainties=uncertainties,
            )
        )
    if set(confirmations) - allowed_confirmations:
        raise ValueError("Verificación no corresponde a ninguna condición de este caso")
    return validated
