"""Opt-in explícito: esta prueba consume OpenAI y nunca usa fixtures como respuesta."""

import asyncio
import os
from decimal import Decimal

import pytest

from procurement.agent import analyze


@pytest.mark.live
@pytest.mark.skipif(os.getenv("RUN_LIVE_TESTS") != "1", reason="OpenAI live requiere opt-in")
def test_openai_originals(case):
    assert os.getenv("OPENAI_API_KEY") and os.getenv("OPENAI_MODEL"), "Configurar clave y modelo"
    context, output = asyncio.run(analyze(case))
    assert len(context.candidates) == 14
    assert len(output.explanations) == 14
    assert context.result.optimal
    assert context.result.total.gross == Decimal("4577.22")
    assert sum(o.excluded for o in context.offers) == 2
    assert any(u.kind == "stock" for o in context.offers for u in o.uncertainties)
