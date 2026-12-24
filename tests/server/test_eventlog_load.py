"""Più aziende insieme sugli event log: ogni risposta è giusta, è la propria, e i doppi invii non raddoppiano.

La stessa prova di ``scripts/load_test/eventlog.py``, piccola, a ogni modifica.
"""

from __future__ import annotations

import asyncio

import httpx

from scripts.load_test.eventlog import main, options


def test_companies_working_at_the_same_moment_get_their_own_right_answers():
    from backend.app import app

    async def run():
        async with app.router.lifespan_context(app):
            return await main(options(["--users", "4", "--seconds", "3", "--cases", "150"]), httpx.ASGITransport(app=app))

    report = asyncio.run(run())
    assert report["wrong"] == []
    # Ogni azienda ha fatto almeno un giro di tutte le letture, da M1 a M6, e M10.
    for read in ("M1 gruppi", "M2 aderenza", "M2 regole", "M3 tempi", "M4-M5 documenti", "M6 diagnosi", "M10 inefficienze"):
        assert report["seconds"][read]["count"] >= 4
