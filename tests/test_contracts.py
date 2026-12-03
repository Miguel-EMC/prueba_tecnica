from decimal import Decimal

import pytest
from pydantic import ValidationError

from procurement.ingestion import FILES, case_from_bytes
from procurement.models import ProcurementPolicy
from procurement.validation import validate_candidates


def test_originals(case, candidates):
    """T-QA-01, T-QA-03: cobertura y condiciones originales."""
    assert len(case.requests) == 4 and len(case.suppliers) == 3
    assert len(candidates) == 14
    assert {s.supplier_id: len(s.items) for s in case.sources if s.items} == {
        "A": 5,
        "B": 5,
        "C": 4,
    }
    c = [o for o in candidates if o.supplier_id == "C"]
    assert [o.stock_sales for o in c] == [None, None, 40, None]
    assert c[0].units_per_sale == 10 and c[0].validity_days == 15
    assert next(o for o in candidates if o.supplier_id == "B").sale_price == "17.70"
    assert all(len(s.sha256) == 64 for s in case.sources)


def test_missing_and_bad_source(case):
    """T-QA-02: no completar fuentes faltantes o filas ilegibles.

    La ingesta generalizada (procurement/ingestion.py) ya no exige exactamente tres
    cotizaciones: quitar una (p. ej. FILES[2]) deja un caso igualmente válido con dos.
    Lo que sigue siendo obligatorio es un único archivo de solicitud y uno de
    proveedores, y que cada fila de una cotización sea legible.
    """
    files = {s.filename: s.content.encode() for s in case.sources}
    del files[FILES[0]]
    with pytest.raises(ValueError):
        case_from_bytes(files)
    files = {s.filename: s.content.encode() for s in case.sources}
    files[FILES[2]] = b"a,b\n1\n"
    with pytest.raises(ValueError):
        case_from_bytes(files)


@pytest.mark.parametrize("price", ["NaN", "-1", "0", "Infinity", "1.001", "foo"])
def test_invalid_money(candidates, price):
    """T-PO-01: importes inválidos."""
    with pytest.raises(ValidationError):
        type(candidates[0]).model_validate({**candidates[0].model_dump(), "sale_price": price})


def test_evidence_and_references(case, candidates):
    """T-QA-04, T-PO-01: evidencia, referencias y duplicados."""
    candidates[0].price_evidence.quote = "fragmento inventado"
    with pytest.raises(ValueError, match="evidencia"):
        validate_candidates(case, candidates)


def test_duplicate_and_reference(case, candidates):
    with pytest.raises(ValueError, match="duplicados"):
        validate_candidates(case, candidates + candidates[:1])
    candidates[0].supplier_id = "inventado"
    with pytest.raises(ValueError, match="referencia"):
        validate_candidates(case, candidates)


def test_policy():
    assert ProcurementPolicy(tax_rate="0.18").tax_rate == Decimal("0.18")
    with pytest.raises(ValidationError):
        ProcurementPolicy(tax_rate=0.18)


def test_stock_zero_and_null(case, candidates):
    """T-PO-02: no confundir cero con desconocido."""
    candidates[0].stock_sales = 0
    source = next(s for s in case.sources if s.source_id == candidates[0].source_id)
    source.content = source.content.replace("15.50,500", "15.50,0")
    evidence = candidates[0].stock_evidence
    evidence.quote = evidence.quote.replace("15.50,500", "15.50,0")
    source.items[0].text = source.items[0].text.replace("15.50,500", "15.50,0")
    validated = validate_candidates(case, candidates)
    assert validated[0].candidate.stock_sales == 0
    assert not any(u.kind == "stock" for u in validated[0].uncertainties)
    assert any(u.kind == "stock" for u in validated[-1].uncertainties)


def test_hallucinated_numbers(case, candidates):
    """Una evidencia real no autoriza cambiar el importe ni inventar disponibilidad."""
    candidates[0].sale_price = "75.00"
    with pytest.raises(ValueError, match="Precio"):
        validate_candidates(case, candidates)
