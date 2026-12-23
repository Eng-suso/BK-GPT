"""F1 (ADR-002): i macroprocessi di un'azienda, dalle API e su PostgreSQL."""

from __future__ import annotations

import os
import random
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from backend import workspace_database as wd  # noqa: E402
from backend.security import acting_as  # noqa: E402
from tests.eventlog.test_eventlog_api import _tenant  # noqa: E402

BASE = "/v1/workspace"


class Company:
    """Un'azienda con un progetto, vista dalle API."""

    def __init__(self, client: TestClient, headers: dict[str, str]) -> None:
        self.client, self.headers = client, headers
        self.id = self.call("post", "/clients", {"name": f"Rossi {uuid.uuid4().hex[:6]}"})["id"]
        self.project = self.call("post", "/projects", {"client_id": self.id, "name": "Acquisti"})["id"]

    def answer(self, method: str, path: str, body: object = None, headers: dict[str, str] | None = None):
        options = {} if body is None else {"json": body}
        return getattr(self.client, method)(BASE + path, headers=headers or self.headers, **options)

    def call(self, method: str, path: str, body: object = None):
        answer = self.answer(method, path, body)
        assert answer.status_code < 300, answer.text
        return answer.json() if answer.content else None

    def macro(self, name: str, **fields) -> str:
        return self.call("post", f"/clients/{self.id}/macro-processes", {"name": name, **fields})["id"]

    def process(self, name: str, **fields) -> str:
        return self.call("post", f"/projects/{self.project}/processes", {"name": name, **fields})["id"]

    def tree(self) -> list[dict]:
        return self.call("get", f"/clients/{self.id}/macro-processes")

    def outline(self) -> list[tuple[int, str]]:
        return [(macro["level"], macro["name"]) for macro in self.tree()]

    def labels(self, process_id: str) -> list[str]:
        found = self.call("get", f"/clients/{self.id}/processes")
        return next(process["macro_processes"] for process in found if process["id"] == process_id)


@pytest.fixture(scope="module")
def client():
    from backend.app import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def company(client) -> Company:
    return Company(client, _tenant())


def test_three_levels_are_read_from_the_top_down(company):
    pay = company.macro("Dalla richiesta al pagamento", owner="Anna Bianchi", framework_code="4.2")
    hire = company.macro("Dalla selezione all'assunzione")
    order = company.macro("Ordini", parent_id=pay)
    urgent = company.macro("Ordini urgenti", parent_id=order)

    assert company.outline() == [
        (0, "Dalla richiesta al pagamento"), (1, "Ordini"), (2, "Ordini urgenti"), (0, "Dalla selezione all'assunzione"),
    ]
    first = company.tree()[0]
    assert (first["owner"], first["framework_code"], first["parent_id"]) == ("Anna Bianchi", "4.2", None)

    # Togliere quello di mezzo non perde cio' che conteneva; l'ordine fra pari si cambia.
    company.call("delete", f"/macro-processes/{order}")
    assert next(macro for macro in company.tree() if macro["id"] == urgent)["parent_id"] == pay
    company.call("patch", f"/macro-processes/{hire}", {"position": 0})
    assert company.outline()[0] == (0, "Dalla selezione all'assunzione")
    assert company.outline()[1:] == [(0, "Dalla richiesta al pagamento"), (1, "Ordini urgenti")]


def test_a_process_sits_in_two_macroprocesses_each_with_its_own_order(company):
    supplier, order, invoice = (company.process(name) for name in ("Verificare il fornitore", "Ordinare", "Registrare la fattura"))
    pay, quality = company.macro("Dalla richiesta al pagamento"), company.macro("Qualità dei fornitori")

    company.call("patch", f"/macro-processes/{pay}", {"process_ids": [supplier, order, invoice]})
    company.call("patch", f"/macro-processes/{quality}", {"process_ids": [invoice, supplier]})

    assert [macro["process_ids"] for macro in company.tree()] == [[supplier, order, invoice], [invoice, supplier]]
    assert company.labels(supplier) == ["Dalla richiesta al pagamento", "Qualità dei fornitori"]
    assert company.labels(order) == ["Dalla richiesta al pagamento"]
    # Togliere il contenitore non toglie i processi.
    company.call("delete", f"/macro-processes/{pay}")
    assert company.labels(order) == [] and company.labels(supplier) == ["Qualità dei fornitori"]


def test_a_container_never_ends_up_inside_itself(company):
    top = company.macro("Acquisti")
    middle = company.macro("Ordini", parent_id=top)
    bottom = company.macro("Ordini urgenti", parent_id=middle)

    for parent in (top, middle, bottom):
        refused = company.answer("patch", f"/macro-processes/{top}", {"parent_id": parent})
        assert refused.status_code == 409 and "Acquisti" in refused.json()["error"]["message"]
    assert company.outline() == [(0, "Acquisti"), (1, "Ordini"), (2, "Ordini urgenti")]


def test_two_moves_at_the_same_time_cannot_close_a_loop(company):
    for attempt in range(5):
        one, other = company.macro(f"Uno {attempt}"), company.macro(f"Altro {attempt}")
        with ThreadPoolExecutor(2) as pool:
            answers = list(pool.map(
                lambda pair: company.answer("patch", f"/macro-processes/{pair[0]}", {"parent_id": pair[1]}).status_code,
                [(one, other), (other, one)],
            ))
        assert sorted(answers) == [200, 409]
        # Un ciclo farebbe sparire entrambi dall'elenco.
        assert {one, other} <= {macro["id"] for macro in company.tree()}


def _together(*calls) -> list[int]:
    with ThreadPoolExecutor(len(calls)) as pool:
        return [answer.result().status_code for answer in [pool.submit(company.answer, *call) for company, *call in calls]]


def test_the_same_process_placed_from_both_sides_at_once(company):
    order = company.process("Ordinare")
    for attempt in range(12):
        name = f"Acquisti {attempt}"
        macro = company.macro(name)
        assert _together(
            (company, "patch", f"/processes/{order}", {"macro_processes": [name]}),
            (company, "patch", f"/macro-processes/{macro}", {"process_ids": [order]}),
        ) == [200, 200]
        assert company.labels(order) == [name]


def test_projects_moved_at_the_same_time_never_block_each_other(company, client):
    sister = Company(client, company.headers)
    projects = [company.call("post", "/projects", {"client_id": company.id, "name": f"Progetto {n}"})["id"] for n in range(2)]
    orders = [company.call("post", f"/projects/{project}/processes", {"name": "Ordinare"})["id"] for project in projects]
    pay = company.macro("Dalla richiesta al pagamento")
    for attempt in range(8):
        here, there = (company, sister) if attempt % 2 == 0 else (sister, company)
        pay = next(macro["id"] for macro in here.tree() if macro["name"] == "Dalla richiesta al pagamento")
        here.call("patch", f"/macro-processes/{pay}", {"process_ids": orders})
        *moved, sorted_ = _together(
            *((company, "patch", f"/projects/{project}", {"client_id": there.id}) for project in projects),
            (company, "patch", f"/macro-processes/{pay}", {"process_ids": orders[::-1]}),
        )
        # Il riordino passa, o trova i processi gia' nell'altra azienda.
        assert moved == [200, 200] and sorted_ in (200, 422)
        assert here.tree()[0]["process_ids"] == []
        assert sorted(there.tree()[0]["process_ids"]) == sorted(orders)


def test_a_list_read_before_a_colleague_changed_it_is_refused(company):
    order, invoice = company.process("Ordinare"), company.process("Registrare la fattura")
    pay = company.macro("Dalla richiesta al pagamento", process_ids=[order, invoice])
    supplier = company.process("Verificare il fornitore", macro_processes=["Dalla richiesta al pagamento"])

    change = {"process_ids": [invoice, order], "previous_process_ids": [order, invoice]}
    refused = company.answer("patch", f"/macro-processes/{pay}", change)
    assert refused.status_code == 409 and "nel frattempo" in refused.json()["error"]["message"]
    assert company.tree()[0]["process_ids"] == [order, invoice, supplier]
    company.call("patch", f"/macro-processes/{pay}", {**change, "previous_process_ids": [order, invoice, supplier]})
    assert company.tree()[0]["process_ids"] == [invoice, order]


def test_an_archived_company_lists_no_macroprocesses(company):
    company.macro("Acquisti", process_ids=[company.process("Ordinare")])
    company.call("post", f"/clients/{company.id}/archive", {})
    assert company.tree() == []


def test_the_same_name_twice_is_one_macroprocess(company):
    company.macro("Dalla richiesta al pagamento")
    assert company.answer(
        "post", f"/clients/{company.id}/macro-processes", {"name": " dalla RICHIESTA  al pagamento "}
    ).status_code == 409
    assert company.answer("post", f"/clients/{company.id}/macro-processes", {"name": "  "}).status_code == 422

    supplier = company.process("Verificare il fornitore", macro_processes=["dalla richiesta al pagamento", "Qualità", "qualità "])
    assert company.outline() == [(0, "Dalla richiesta al pagamento"), (0, "Qualità")]
    # Rinominare il macroprocesso vale per tutti i processi che contiene.
    quality = company.tree()[1]["id"]
    company.call("patch", f"/macro-processes/{quality}", {"name": "Qualità dei fornitori"})
    assert company.labels(supplier) == ["Dalla richiesta al pagamento", "Qualità dei fornitori"]
    # Tolto dal processo, il macroprocesso resta: ha un responsabile e un posto suoi.
    company.call("patch", f"/processes/{supplier}", {"macro_processes": ["Qualità dei fornitori"]})
    assert [(macro["name"], macro["process_ids"]) for macro in company.tree()] == [
        ("Dalla richiesta al pagamento", []), ("Qualità dei fornitori", [supplier]),
    ]


def test_an_archived_process_comes_back_where_it_was(company):
    order, invoice, late = (company.process(name) for name in ("Ordinare", "Registrare la fattura", "Pagare"))
    pay = company.macro("Dalla richiesta al pagamento")
    company.call("patch", f"/macro-processes/{pay}", {"process_ids": [order, invoice]})
    company.call("post", f"/processes/{order}/archive", {})
    assert company.tree()[0]["process_ids"] == [invoice]

    # Chi riordina non vede il processo archiviato: non deve perderlo.
    company.call("patch", f"/macro-processes/{pay}", {"process_ids": [late, invoice]})
    company.call("post", f"/processes/{order}/restore")
    assert company.tree()[0]["process_ids"] == [late, invoice, order]

    company.call("delete", f"/processes/{order}")
    assert company.tree()[0]["process_ids"] == [late, invoice]


def test_a_company_contains_only_its_own(company, client):
    pay, order = company.macro("Dalla richiesta al pagamento"), company.process("Ordinare")
    sister = Company(client, company.headers)
    theirs, foreign = sister.macro("Vendite"), sister.process("Vendere")

    assert company.answer("patch", f"/macro-processes/{pay}", {"parent_id": theirs}).status_code == 404
    for ids in ([foreign], [order, order], ["non-esiste"]):
        assert company.answer("patch", f"/macro-processes/{pay}", {"process_ids": ids}).status_code == 422

    # Un progetto che passa a un'altra azienda porta i nomi, non i macroprocessi della prima.
    company.call("patch", f"/macro-processes/{pay}", {"process_ids": [order]})
    company.call("patch", f"/projects/{company.project}", {"client_id": sister.id})
    assert company.tree()[0]["process_ids"] == []
    assert [(macro["name"], macro["process_ids"]) for macro in sister.tree()] == [
        ("Vendite", []), ("Dalla richiesta al pagamento", [order]),
    ]


def test_another_account_sees_and_changes_nothing(company):
    pay, order = company.macro("Dalla richiesta al pagamento"), company.process("Ordinare")
    before, stranger = company.tree(), _tenant()

    def refused(method: str, path: str, body: object = None) -> bool:
        return company.answer(method, path, body, headers=stranger).status_code == 404

    assert company.answer("get", f"/clients/{company.id}/macro-processes", headers=stranger).json() == []
    assert refused("post", f"/clients/{company.id}/macro-processes", {"name": "Intruso"})
    assert refused("patch", f"/macro-processes/{pay}", {"name": "Intruso"})
    assert refused("patch", f"/macro-processes/{pay}", {"process_ids": [order]})
    assert refused("delete", f"/macro-processes/{pay}")
    assert company.tree() == before


def test_deleting_the_company_leaves_nothing_behind(company):
    top = company.macro("Acquisti")
    company.macro("Ordini", parent_id=top)
    company.call("patch", f"/macro-processes/{top}", {"process_ids": [company.process("Ordinare")]})
    company.call("delete", f"/clients/{company.id}")
    assert company.tree() == []


def test_secret_random_hierarchies_match_a_plain_model():
    """Mosse a caso contro un modello di poche righe: chi contiene chi, in che ordine, e quali mosse si rifiutano."""
    seed = int(os.environ.get("DELIR_SECRET_SEED") or random.SystemRandom().randrange(1 << 32))
    rng = random.Random(seed)
    with acting_as(f"t-{uuid.uuid4().hex}"):
        company = wd.create_client(name="Azienda a caso")["id"]
        project = wd.create_project(company, "Progetto")["id"]
        processes = [wd.create_process(project, f"Processo {n}")["id"] for n in range(6)]
        parents: dict[str, str | None] = {}
        members: dict[str, list[str]] = {}

        def above(macro: str | None) -> list[str]:
            return [] if macro is None else [macro, *above(parents[macro])]

        for step in range(60):
            move = rng.choice(["add", "add", "move", "move", "fill", "drop"])
            target = rng.choice([None, *parents])
            if move == "add" or not parents:
                created = wd.create_macro_process(company, f"Macro {step}", parent_id=target)["id"]
                parents[created], members[created] = target, []
                continue
            macro = rng.choice(list(parents))
            if move == "move":
                if macro in above(target):
                    with pytest.raises(wd.MacroProcessConflict):
                        wd.update_macro_process(macro, parent_id=target)
                else:
                    wd.update_macro_process(macro, parent_id=target)
                    parents[macro] = target
            elif move == "fill":
                members[macro] = rng.sample(processes, rng.randint(0, len(processes)))
                wd.update_macro_process(macro, process_ids=members[macro])
            else:
                wd.delete_macro_process(macro)
                parents = {one: parents[macro] if parent == macro else parent for one, parent in parents.items() if one != macro}
                del members[macro]

            found = {item["id"]: item for item in wd.list_macro_processes(company)}
            assert {one: item["parent_id"] for one, item in found.items()} == parents, f"DELIR_SECRET_SEED={seed}"
            assert {one: item["process_ids"] for one, item in found.items()} == members, f"DELIR_SECRET_SEED={seed}"
            assert all(item["level"] == len(above(one)) - 1 for one, item in found.items()), f"DELIR_SECRET_SEED={seed}"
        wd.delete_client(company)
