"""Le prime richieste di un account nuovo arrivano insieme: la riga del consulente nasce una volta sola."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import text

from backend.settings import settings

pytestmark = pytest.mark.skipif(not settings.canonical_database_url, reason="serve CANONICAL_DATABASE_URL")


def test_the_first_requests_of_an_account_do_not_collide():
    from backend.db.session import _known_consultants, canonical_session

    # La collisione dipende da quale indice arriva prima: ne capita una ogni ottanta account.
    together, accounts = 8, [str(uuid.uuid4()) for _ in range(400)]
    start = Barrier(together)

    def first_requests(_: int) -> int:
        seen = 0
        for who in accounts:
            start.wait(timeout=30)
            _known_consultants.discard(who)
            with canonical_session(who) as session:
                seen += session.execute(
                    text("SELECT count(*) FROM consultant WHERE id = CAST(:id AS uuid)"), {"id": who}
                ).scalar_one()
        return seen

    with ThreadPoolExecutor(together) as pool:
        assert list(pool.map(first_requests, range(together))) == [len(accounts)] * together
