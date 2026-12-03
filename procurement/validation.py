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

TAX_MARKERS = {"sin_igv": "excludes_tax", "inc_igv": "includes_tax"}
PRESENTATION_UNIT_WORDS = ("unidad", "resma", "paquete", "c/u")


class StructuralSourceError(ValueError):
    """Fuente ilegible o ambigua (columnas, formato): no depende de qué producto se le

    asocie, así que ningún reintento del agente la corrige — hay que corregir el archivo.
    """


def check_evidence(source, evidence: Evidence | None, *, required=True, label=""):
    if evidence is None:
        if required:
            raise ValueError(f"Falta evidencia{f' ({label})' if label else ''}")
        return
    lines = source.content.splitlines()
    if evidence.end_line > len(lines) or evidence.quote not in "\n".join(
        lines[evidence.start_line - 1 : evidence.end_line]
    ):
        raise ValueError(f"{source.source_id}: evidencia inexistente")


def _extract_mechanical(source, item) -> dict:
    """Precio, stock y base fiscal de un ítem, leídos de la fuente sin elegir producto."""
    if source.filename.casefold().endswith(".csv"):
        try:
            delimiter = (
                csv.Sniffer().sniff(source.content.splitlines()[0], delimiters=",;").delimiter
            )
            row = list(csv.DictReader(io.StringIO(source.content), delimiter=delimiter))[
                int(item.item_id) - 1
            ]
            price_columns = [key for key in row if "precio" in key.casefold()]
            stock_columns = [key for key in row if key.casefold() in {"stock", "disponible"}]
            if len(price_columns) != 1 or len(stock_columns) != 1:
                raise StructuralSourceError(
                    f"{source.source_id}: columnas de precio/disponibilidad ambiguas"
                )
            price = Decimal(row[price_columns[0]].replace(",", "."))
            stock = int(row[stock_columns[0]])
            column = price_columns[0].casefold()
            tax_basis = next((v for k, v in TAX_MARKERS.items() if k in column), None)
            if tax_basis is None:
                raise StructuralSourceError(
                    f"{source.source_id}: base fiscal no identificable en la cabecera"
                )
            presentation = row.get("unidad_venta", row.get("presentacion", "")) or item.text
        except (csv.Error, IndexError, KeyError) as exc:
            raise StructuralSourceError(f"{source.source_id}: fila o columnas inválidas") from exc
        tax_evidence = Evidence(start_line=1, end_line=1, quote=source.content.splitlines()[0])
    else:
        prices = re.findall(r"S/\s*(\d+(?:[.,]\d{1,2})?)", item.text)
        if len(prices) != 1:
            raise StructuralSourceError(
                f"{source.source_id}:{item.item_id}: precio no identificable en el texto"
            )
        price = Decimal(prices[0].replace(",", "."))
        stocks = re.findall(r"(?:quedan|stock\s*[:=]?)\s*(\d+)", item.text, flags=re.I)
        stock = int(stocks[0]) if len(stocks) == 1 else None
        tax_basis = "excludes_tax" if "no incluyen IGV" in source.content else "unknown"
        presentation = item.text
        tax_line = next(
            (i for i, line in enumerate(source.content.splitlines(), 1) if "IGV" in line), None
        )
        tax_evidence = (
            Evidence(
                start_line=tax_line,
                end_line=tax_line,
                quote=source.content.splitlines()[tax_line - 1],
            )
            if tax_line
            else Evidence(start_line=item.start_line, end_line=item.end_line, quote=item.text)
        )
    return {
        "price": price,
        "stock": stock,
        "tax_basis": tax_basis,
        "presentation": presentation,
        "tax_evidence": tax_evidence,
    }


def _units_per_sale(normalized: str, base_unit: str) -> int | None:
    if base_unit == "kg":
        sizes = re.findall(r"(\d+)\s*kg", normalized)
        return int(sizes[0]) if sizes else 1 if "kilo" in normalized else None
    if "docena" in normalized:
        return 12
    sizes = re.findall(r"(?:caja|paquete)\s*(?:x|de)\s*(\d+)", normalized)
    has_unit_word = any(w in normalized for w in PRESENTATION_UNIT_WORDS)
    return int(sizes[0]) if sizes else 1 if has_unit_word else None


def check_numeric_source(source, item, candidate):
    """Comprueba cifras originales sin elegir productos ni resolver equivalencias."""
    mech = _extract_mechanical(source, item)
    csv_source = source.filename.casefold().endswith(".csv")
    if mech["price"] != Decimal(candidate.sale_price):
        raise ValueError(
            "Precio interpretado no coincide con la fuente"
            if csv_source
            else "Precio interpretado no coincide con el importe cotizado"
        )
    if candidate.stock_sales != mech["stock"]:
        raise ValueError(
            "Stock interpretado no coincide con la fuente"
            if csv_source
            else "Stock no informado o diferente del texto original"
        )
    if candidate.tax_basis != mech["tax_basis"]:
        raise ValueError(
            "Base fiscal no coincide con la cabecera"
            if csv_source
            else "Base fiscal contradice la cotización"
        )
    size = _units_per_sale(mech["presentation"].casefold(), candidate.base_unit)
    if size != candidate.units_per_sale:
        raise ValueError("Contenido de presentación no coincide o requiere aclaración")


def derive_offer_fields(source, item, request) -> dict:
    """Calcula los campos mecánicos de un OfferCandidate: nunca los decide el agente."""
    mech = _extract_mechanical(source, item)
    units_per_sale = _units_per_sale(mech["presentation"].casefold(), request.base_unit)
    if units_per_sale is None:
        raise ValueError(
            f"{source.source_id}:{item.item_id}: tamaño de presentación no identificable "
            f"para la unidad {request.base_unit}"
        )
    evidence = Evidence(start_line=item.start_line, end_line=item.end_line, quote=item.text)
    return {
        "supplier_id": source.supplier_id,
        "description": item.text,
        "presentation": item.text,
        "units_per_sale": units_per_sale,
        "base_unit": request.base_unit,
        "sale_price": str(mech["price"]),
        "currency": "PEN",
        "tax_basis": mech["tax_basis"],
        "stock_sales": mech["stock"],
        "stock_evidence": evidence if mech["stock"] is not None else None,
        "price_evidence": evidence,
        "presentation_evidence": evidence,
        "tax_evidence": mech["tax_evidence"],
    }


def validate_one(
    case: ProcurementCase,
    candidate: OfferCandidate,
    confirmations: dict | None = None,
    now: datetime | None = None,
) -> tuple[ValidatedOffer, set[str]]:
    """Valida un único candidato ya construido; no comprueba cobertura del caso completo."""
    now = now or utcnow()
    confirmations = confirmations or {}
    sources = {s.source_id: s for s in case.sources if s.items}
    requests = {r.request_id: r for r in case.requests}
    source = sources.get(candidate.source_id)
    if source is None:
        raise ValueError(f"{candidate.offer_id}: fuente ajena al caso activo")
    if candidate.supplier_id != source.supplier_id or candidate.request_id not in requests:
        raise ValueError(f"{candidate.offer_id}: referencia de proveedor/producto inválida")
    request = requests[candidate.request_id]
    if candidate.base_unit != request.base_unit:
        raise ValueError(f"{candidate.offer_id}: unidad base no convertible")
    item = next((i for i in source.items if i.item_id == candidate.item_id), None)
    if item is None:
        raise ValueError(f"{candidate.offer_id}: artículo ajeno a la fuente")
    check_numeric_source(source, item, candidate)
    check_evidence(source, candidate.price_evidence, label=f"{candidate.offer_id}:price")
    check_evidence(
        source, candidate.presentation_evidence, label=f"{candidate.offer_id}:presentation"
    )
    if not (
        candidate.price_evidence.start_line <= item.end_line
        and candidate.price_evidence.end_line >= item.start_line
    ):
        raise ValueError("Precio debe referenciar el artículo correspondiente")
    check_evidence(source, candidate.tax_evidence, label=f"{candidate.offer_id}:tax")
    if candidate.tax_basis == "unknown":
        raise ValueError("Base fiscal desconocida")
    if candidate.stock_sales is not None:
        check_evidence(source, candidate.stock_evidence, label=f"{candidate.offer_id}:stock")
    assessment_ids = [a.requirement_id for a in candidate.assessments]
    if len(set(assessment_ids)) != len(assessment_ids) or set(assessment_ids) != {
        r.requirement_id for r in request.requirements
    }:
        raise ValueError("Evaluación incompleta o duplicada de especificaciones")
    reasons = []
    uncertainties = []
    used: set[str] = set()

    def uncertainty(key, kind, message, requirement_id=None):
        return Uncertainty(
            uncertainty_id=key,
            kind=kind,
            source_id=source.source_id,
            offer_id=None if kind == "validity" else candidate.offer_id,
            requirement_id=requirement_id,
            message=message,
        )

    def confirmation(key):
        used.add(key)
        value = confirmations.get(key)
        if value and value.source_sha256 != source.sha256:
            return None  # Una confirmación no se transfiere a otra versión de fuente.
        if value and value.timestamp > now:
            raise ValueError("Verificación humana con fecha futura")
        return value

    for assessment in candidate.assessments:
        check_evidence(
            source,
            assessment.evidence,
            required=assessment.state != "unconfirmed",
            label=f"{candidate.offer_id}:{assessment.requirement_id}",
        )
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
        check_evidence(source, candidate.validity_evidence, label=f"{candidate.offer_id}:validity")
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
    return (
        ValidatedOffer(
            candidate=candidate,
            excluded=bool(reasons),
            reasons=reasons,
            uncertainties=uncertainties,
        ),
        used,
    )


def validate_candidates(
    case: ProcurementCase,
    candidates: list[OfferCandidate],
    excluded_items: list | None = None,
    verifications: list[HumanVerification] | None = None,
    now: datetime | None = None,
) -> list[ValidatedOffer]:
    now = now or utcnow()
    sources = {s.source_id: s for s in case.sources if s.items}
    expected = {(s.source_id, i.item_id) for s in sources.values() for i in s.items}
    excluded_items = excluded_items or []
    actual = [(c.source_id, c.item_id) for c in candidates]
    excluded_pairs = [(e.source_id, e.item_id) for e in excluded_items]
    combined = actual + excluded_pairs
    if len(combined) != len(set(combined)) or set(combined) != expected:
        missing = sorted(expected - set(combined))
        duplicated = sorted({pair for pair in combined if combined.count(pair) > 1})
        unknown = sorted(set(combined) - expected)
        raise ValueError(
            f"Cobertura incompleta o artículos duplicados. "
            f"Faltan {missing}. Duplicados {duplicated}. No reconocidos {unknown}."
        )
    for excluded in excluded_items:
        source = sources.get(excluded.source_id)
        if source is None:
            raise ValueError(f"{excluded.source_id}: fuente ajena al caso activo")
        check_evidence(
            source, excluded.evidence, label=f"{excluded.source_id}:{excluded.item_id}:exclusion"
        )
    confirmations = {v.uncertainty_id: v for v in verifications or []}
    allowed_confirmations: set[str] = set()
    validated = []
    for original in candidates:
        candidate = original.model_copy(deep=True)
        offer, used = validate_one(case, candidate, confirmations, now)
        allowed_confirmations |= used
        validated.append(offer)
    if set(confirmations) - allowed_confirmations:
        raise ValueError("Verificación no corresponde a ninguna condición de este caso")
    return validated
