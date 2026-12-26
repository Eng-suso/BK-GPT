"""KD-M3: gli archivi congelati ridanno le tabelle pubblicate, e non contengono altro.

Si rimisurano i BPMN salvati, non si ridisegnano i piani: miner e compilatore
del prodotto vanno avanti, le baseline no.
"""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

import pytest

from scripts.benchmark_kdb import RESULTS
from tests.evals.kdb import corpus
from tests.evals.kdb.baselines import FROZEN, PUBLISHED, _read
from tests.evals.kdb.evaluate import Outcome, score
from tests.evals.kdb.live import file_name

TABLES = sorted((RESULTS / "baselines").glob("*/*.json"))
ARCHIVES = sorted(FROZEN.glob("*.zip"))
# Cio' che dipende solo dal disegno e dal valutatore. `knowledge` passa dal prodotto, che cambia.
MEASURES = ("counts", "behaviour", "similarity", "quality")
SECRET = re.compile(r"sk-[A-Za-z0-9_-]{16,}|Bearer\s+[A-Za-z0-9._-]{16,}|api[_-]?key|postgres(ql)?://", re.I)


def test_ci_sono_tabelle_e_archivi_da_controllare() -> None:
    assert TABLES and ARCHIVES


@pytest.mark.parametrize("table", TABLES, ids=lambda path: f"{path.parent.name}-{path.stem}")
def test_i_disegni_congelati_ridanno_la_tabella(table: Path) -> None:
    frozen = json.loads(table.read_text(encoding="utf-8"))
    try:
        instances = {instance.id: instance for instance in corpus.load(table.parent.name)}
    except corpus.DatasetMissing as missing:
        pytest.skip(str(missing))
    assert {row["instance"] for row in frozen["processes"]} | set(frozen["missing"]) == set(instances)
    with zipfile.ZipFile(table.with_suffix(".bpmn.zip")) as book:
        drawn = {name: book.read(name).decode("utf-8") for name in book.namelist()}
    for row in frozen["processes"]:
        name = row["instance"]
        plan = {} if frozen["engine"] == PUBLISHED else _read("live", name)
        found = score(
            instances[name],
            Outcome(drawn.get(f"{name.replace(':', '_')}.bpmn"), plan=plan.get("plan"), glossary=_read("glossary", name) if plan else {}),
        ).as_dict()
        again = json.loads(json.dumps({key: found.get(key) for key in MEASURES}))
        assert again == {key: row.get(key) for key in MEASURES}, name


@pytest.mark.parametrize("archive", ARCHIVES, ids=lambda path: path.stem)
def test_negli_archivi_solo_istanze_aperte_e_nessuna_chiave(archive: Path) -> None:
    families = json.loads(corpus.SPLITS_FILE.read_text(encoding="utf-8"))["families"].values()
    opened = {file_name(name) for family in families if family["split"] in {"A", "B"} for name in family["members"]}
    with zipfile.ZipFile(archive) as book:
        assert book.namelist() and set(book.namelist()) <= opened, "lo split C non si congela"
        for name in book.namelist():
            assert not SECRET.search(book.read(name).decode("utf-8")), name
