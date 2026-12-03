"""Interpretación esperada REVISADA de los originales: fixture, nunca parser productivo."""

import csv
import hashlib
import io
import os
import uuid
from pathlib import Path

import psycopg
import pytest

from procurement.ingestion import load_case
from procurement.models import Evidence, OfferCandidate, RequirementAssessment

ROOT = Path(__file__).resolve().parents[1]
BASE_DSN = os.getenv(
    "PROCUREMENT_DB", "postgresql+psycopg://procurement:procurement@localhost:5433/procurement"
)


@pytest.fixture
def test_db():
    """Base Postgres nueva y descartable por prueba, en el mismo servidor del docker
    compose del proyecto (nunca la base `procurement` de desarrollo). Aislamiento real
    entre pruebas sin introducir un motor distinto ni simular Postgres con SQLite (el
    esquema usa un índice parcial `postgresql_where` que SQLite no soporta)."""
    admin_dsn = BASE_DSN.replace("postgresql+psycopg://", "postgresql://").rsplit("/", 1)[0]
    name = f"test_{uuid.uuid4().hex[:16]}"
    with psycopg.connect(admin_dsn + "/postgres", autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}"')
    try:
        yield BASE_DSN.rsplit("/", 1)[0] + f"/{name}"
    finally:
        with psycopg.connect(admin_dsn + "/postgres", autocommit=True) as conn:
            conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (name,),
            )
            conn.execute(f'DROP DATABASE "{name}"')


def change_price(case, candidate, new_price):
    """Modificar una cotización sintética y su interpretación, nunca los originales."""
    source = next(s for s in case.sources if s.source_id == candidate.source_id)
    item = next(i for i in source.items if i.item_id == candidate.item_id)
    old = (
        candidate.sale_price.replace(".", ",")
        if candidate.supplier_id == "B"
        else candidate.sale_price
    )
    new = new_price.replace(".", ",") if candidate.supplier_id == "B" else new_price
    old_text = item.text
    new_text = old_text.replace(old, new)
    assert old_text != new_text
    source.content = source.content.replace(old_text, new_text)
    source.sha256 = hashlib.sha256(source.content.encode()).hexdigest()
    item.text = new_text
    candidate.description = candidate.description.replace(old, new)
    candidate.presentation = candidate.presentation.replace(old, new)
    for evidence in [
        candidate.price_evidence,
        candidate.presentation_evidence,
        candidate.stock_evidence,
        *[a.evidence for a in candidate.assessments],
    ]:
        if evidence:
            evidence.quote = evidence.quote.replace(old, new)
    candidate.sale_price = new_price


@pytest.fixture
def case():
    return load_case(ROOT)


@pytest.fixture
def candidates(case):
    # Correspondencias de interpretación manual para hacer pruebas sin consultar un LLM.
    a = [(0, 1), (0, 1), (1, 12), (2, 1), (3, 15)]
    b = [(0, 1), (1, 4), (1, 4), (2, 1), (3, 25)]
    c = [(0, 10, "152.00", None), (1, 12, "22.80", None), (2, 1, "7.20", 40), (3, 1, "4.30", None)]
    result = []
    for source in [s for s in case.sources if s.items]:
        sid = source.supplier_id
        rows = (
            list(csv.DictReader(io.StringIO(source.content), delimiter=";" if sid == "B" else ","))
            if sid != "C"
            else []
        )
        for index, item in enumerate(source.items):
            mapping = {"A": a, "B": b, "C": c}[sid][index]
            request = case.requests[mapping[0]]
            evidence = Evidence(start_line=item.start_line, end_line=item.end_line, quote=item.text)
            header = Evidence(start_line=1, end_line=1, quote=source.content.splitlines()[0])
            tax_line = next(
                (
                    i
                    for i, line in enumerate(source.content.splitlines(), 1)
                    if "Los precios no incluyen IGV" in line
                ),
                None,
            )
            tax = (
                Evidence(
                    start_line=tax_line,
                    end_line=tax_line,
                    quote=source.content.splitlines()[tax_line - 1],
                )
                if sid == "C"
                else header
            )
            if sid == "A":
                price, stock = rows[index]["precio_unitario_sin_igv"], int(rows[index]["stock"])
            elif sid == "B":
                price = rows[index]["precio_soles_inc_igv"].replace(",", ".")
                stock = int(rows[index]["disponible"])
            else:
                price, stock = mapping[2:]
            assessments = []
            for req in request.requirements:
                state = "confirmed"
                if (sid == "A" and index == 1 and "75" in req.text) or (
                    sid == "B"
                    and index == 2
                    and (req.requirement_id == "0" or "borrable" in req.text)
                ):
                    state = "incompatible"
                elif "borrable" in req.text:
                    state = "unconfirmed"
                assessments.append(
                    RequirementAssessment(
                        requirement_id=req.requirement_id,
                        state=state,
                        reason="Comparación manual con especificación",
                        evidence=evidence,
                    )
                )
            result.append(
                OfferCandidate(
                    source_id=source.source_id,
                    item_id=item.item_id,
                    supplier_id=sid,
                    request_id=request.request_id,
                    description=item.text,
                    presentation=item.text,
                    units_per_sale=mapping[1],
                    base_unit=request.base_unit,
                    sale_price=price,
                    currency="PEN",
                    tax_basis="includes_tax" if sid == "B" else "excludes_tax",
                    stock_sales=stock,
                    stock_evidence=evidence if stock is not None else None,
                    price_evidence=evidence,
                    presentation_evidence=evidence,
                    tax_evidence=tax,
                    assessments=assessments,
                    validity_days=15 if sid == "C" else None,
                    valid_until=None,
                    validity_evidence=tax if sid == "C" else None,
                )
            )
    return result
