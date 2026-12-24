"""Richieste nello stesso istante: nessuna fallisce, nessun id si ripete."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

PEOPLE = 6


@pytest.fixture(scope="module")
def client():
    from backend.app import app

    with TestClient(app) as test_client:
        yield test_client


def _together(ask):
    ready = Barrier(PEOPLE)

    def one(number: int):
        ready.wait()
        return ask(number)

    with ThreadPoolExecutor(PEOPLE) as people:
        answers = list(people.map(one, range(PEOPLE)))
    assert [answer.status_code for answer in answers] == [200] * PEOPLE, [answer.text[:200] for answer in answers]
    return [answer.json() for answer in answers]


@pytest.mark.parametrize("suffix", ["", " 2"])
def test_the_same_name_in_many_companies_at_once(client, suffix):
    """Lo stesso cliente, progetto e processo creato da aziende diverse nello stesso momento."""
    name = f"Rossi {uuid.uuid4().hex[:8]}{suffix}"
    companies = [{"X-DeliR-Tenant-ID": f"insieme-{uuid.uuid4().hex[:8]}"} for _ in range(PEOPLE)]
    clients = _together(lambda n: client.post("/v1/workspace/clients", json={"name": name}, headers=companies[n]))
    projects = _together(lambda n: client.post("/v1/workspace/projects", json={"client_id": clients[n]["id"], "name": name}, headers=companies[n]))
    processes = _together(lambda n: client.post(f"/v1/workspace/projects/{projects[n]['id']}/processes", json={"name": name}, headers=companies[n]))
    for made in (clients, projects, processes):
        assert len({item["id"] for item in made}) == PEOPLE
    assert len({item["bpmn_model_id"] for item in processes}) == PEOPLE
