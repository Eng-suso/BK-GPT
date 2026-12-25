"""KD-M3: i motori congelati, la lettura dei sottoprocessi, il passo della corsa, gli intervalli."""

from __future__ import annotations

import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from backend.process_understanding import ProcessUnderstanding
from scripts.benchmark_kdb import PLANS, RESULTS, main
from scripts.kdb_pace import paced
from tests.evals.kdb import baselines, corpus, live
from tests.evals.kdb.engines import draw, use_miner
from tests.evals.kdb.evaluate import told_order
from tests.evals.kdb.live import labels_of
from tests.evals.kdb.quality import bpmn_quality
from tests.evals.kdb.reading import levels, read_model
from tests.evals.kdb.scores import Counts, paired_difference

BOXED = """<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL"><process id="P">
<laneSet id="L"><lane id="l1" name="Acquisti"><flowNodeRef>box</flowNodeRef></lane></laneSet>
<startEvent id="s"/><subProcess id="box" name="Ordine">
  <startEvent id="is"/><task id="a" name="Prepara"/><exclusiveGateway id="g"/><task id="b" name="Invia"/>
  <endEvent id="e1"/><endEvent id="e2"><terminateEventDefinition/></endEvent>
  <sequenceFlow id="i1" sourceRef="is" targetRef="a"/><sequenceFlow id="i2" sourceRef="a" targetRef="g"/>
  <sequenceFlow id="i3" sourceRef="g" targetRef="b"/><sequenceFlow id="i4" sourceRef="b" targetRef="e1"/>
  <sequenceFlow id="i5" sourceRef="g" targetRef="e2"/>
</subProcess>
<boundaryEvent id="late" attachedToRef="box"><timerEventDefinition/></boundaryEvent>
<task id="c" name="Archivia"/><task id="d" name="Sollecita"/><endEvent id="e"/>
<sequenceFlow id="f1" sourceRef="s" targetRef="box"/><sequenceFlow id="f2" sourceRef="box" targetRef="c"/>
<sequenceFlow id="f3" sourceRef="c" targetRef="e"/><sequenceFlow id="f4" sourceRef="late" targetRef="d"/>
<sequenceFlow id="f5" sourceRef="d" targetRef="e"/>
</process></definitions>"""


def _reaches(model, start: str, goal: str) -> bool:
    seen, stack = {start}, [start]
    while stack:
        for node in model.successors()[stack.pop()]:
            if node == goal:
                return True
            if node not in seen:
                seen.add(node)
                stack.append(node)
    return False


def test_il_lavoro_dentro_un_sottoprocesso_si_legge() -> None:
    model = read_model(BOXED)
    assert {node.name for node in model.activities} == {"Prepara", "Invia", "Archivia", "Sollecita"}
    assert _reaches(model, "s", "a") and _reaches(model, "b", "c")
    assert not any(node.terminate for node in model.nodes.values()), "la fine interna non ferma il processo"
    assert model.nodes["a"].lane == "Acquisti", "la corsia del sottoprocesso vale per i suoi passi"
    assert len(list(levels(BOXED))) == 2


def test_senza_sottoprocessi_la_lettura_non_cambia() -> None:
    from tests.evals.bef4llm import parse

    try:
        instances = corpus.load("pmo")[:10]
    except corpus.DatasetMissing as missing:
        pytest.skip(str(missing))
    for instance in instances:
        xml = instance.truth.bpmn or ""
        if "subProcess" not in xml:
            assert read_model(xml) == parse(xml)


def test_un_sottoprocesso_senza_lavoro_dentro_resta_un_passo() -> None:
    """La gestione che parte da un evento ha dentro solo il suo inizio: aprirla farebbe sparire il passo dal conto."""
    xml = BOXED.replace(
        "</process>", '<subProcess id="ev" name="Rispondi al reparto" triggeredByEvent="true"><startEvent id="es"/></subProcess></process>'
    )
    names = {node.name for node in read_model(xml).activities}
    assert names == {"Prepara", "Invia", "Archivia", "Sollecita", "Rispondi al reparto"}


@pytest.fixture(scope="module")
def plan() -> ProcessUnderstanding:
    return ProcessUnderstanding.model_validate_json((PLANS / "facility_gpt_5_6_terra.plan.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("engine", ["B0", "B1", "B2"])
def test_ogni_motore_disegna_un_bpmn_valido_e_sempre_lo_stesso(plan: ProcessUnderstanding, engine: str) -> None:
    before = plan.model_dump_json()
    xml = draw(plan, "Prova", engine)
    assert bpmn_quality(xml)["omg_valid"] and xml == draw(plan, "Prova", engine)
    assert plan.model_dump_json() == before, "il piano congelato non si tocca"


@pytest.mark.parametrize(("engine", "lost", "useless", "gateways"), [("B0", 53, 9, 54), ("B1", 9, 0, 148), ("B2", 9, 2, 218), ("B3", 9, 3, 244)])
def test_i_disegni_congelati_si_misurano_sempre_uguale(engine: str, lost: int, useless: int, gateways: int) -> None:
    """I numeri dell'esperimento precedente. Si rileggono i BPMN: motori e compilatore del prodotto vanno avanti."""
    frozen = json.loads((RESULTS / "previous" / f"{engine}.json").read_text(encoding="utf-8"))
    total = [0, 0, 0]
    with zipfile.ZipFile(RESULTS / "previous" / f"{engine}.bpmn.zip") as book:
        for row in frozen:
            plan = json.loads((PLANS / f"{row['plan']}.plan.json").read_text(encoding="utf-8"))
            xml = book.read(f"{row['plan']}.bpmn").decode("utf-8")
            quality = bpmn_quality(xml)
            found = [told_order(plan, read_model(xml))["steps_lost"], quality["gateways_1_1"], quality["gateways"]]
            assert found == [row["steps_lost"], row["gateways_1_1"], row["gateways"]], row["plan"]
            total = [a + b for a, b in zip(total, found, strict=True)]
    assert total == [lost, useless, gateways]


def test_un_motore_congelato_rifiuta_un_miner_diverso(capsys) -> None:
    for arguments in (["previous", "--engine", "B2"], ["previous", "--engine", "B3", "--eventlog", str(corpus.ROOT)]):
        with pytest.raises(SystemExit):
            main(arguments)
    assert "commit" in capsys.readouterr().err


def test_ogni_testo_letto_dal_valutatore_si_traduce() -> None:
    plan = {
        "steps": [{"label": "Invia", "inputs": ["Ordine"], "outputs": ["Conferma"]}],
        "decisions": [{"question": "Va bene?", "outcome_details": [{"label": "Si", "condition": "Importo sotto soglia"}]}],
    }
    assert {"Invia", "Ordine", "Conferma", "Va bene?", "Si", "Importo sotto soglia"} == set(labels_of(plan, []))


def test_un_piano_senza_glossario_non_si_misura(monkeypatch, tmp_path: Path) -> None:
    row = {"plan": {}, "xml": BOXED, "error": "", "seconds": 1, "waited_seconds": 0}
    for kind, files in (("live", {"pmo_01.json": json.dumps(row)}), ("glossary", {})):
        with zipfile.ZipFile(tmp_path / f"{kind}.zip", "w") as book:
            for name, text in files.items():
                book.writestr(name, text)
    monkeypatch.setattr(baselines, "FROZEN", tmp_path)
    with pytest.raises(FileNotFoundError, match="glossario"):
        baselines.outcome("pmo:01", "B0")
    assert baselines.outcome("pmo:02", "B0") is None


def test_dove_non_c_e_niente_da_trovare_il_confronto_tace() -> None:
    nothing, wrong = Counts().as_dict(), Counts(0, 2, 0).as_dict()
    assert baselines.headline({"counts": {"loop": nothing, "lane": wrong}}) == {"lane": 0.0}


def test_chi_non_inventa_batte_chi_inventa() -> None:
    nothing, wrong = Counts().as_dict(), Counts(0, 2, 0).as_dict()

    def rows(counts: dict) -> list[dict]:
        return [{"instance": name, "family": name, "counts": {"loop": counts}} for name in ("a", "b")]

    assert baselines.compare_engines(rows(wrong), rows(nothing))["loop"]["difference"] == 1.0
    assert baselines.compare_engines(rows(nothing), rows(nothing)) == {}


def test_il_miner_non_si_cambia_a_giro_iniziato(plan: ProcessUnderstanding, tmp_path: Path) -> None:
    draw(plan, "Prova", "B2")
    with pytest.raises(RuntimeError):
        use_miner(tmp_path)


def test_le_etichette_da_tradurre_comprendono_domande_e_corsie(plan: ProcessUnderstanding) -> None:
    raw = plan.model_dump(mode="json")
    labels = labels_of(raw, [BOXED])
    assert {"Acquisti", "Prepara", raw["steps"][0]["label"]} <= set(labels)
    assert len(labels) == len(set(labels)) and all(label.strip() for label in labels)


@pytest.fixture
def busy_provider():
    """Un fornitore che rifiuta la prima richiesta e serve le altre."""
    seen: list[int] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            code = 200 if seen else 429
            seen.append(code)
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/", seen
    server.shutdown()


def test_un_429_si_riattende_e_non_arriva_a_chi_si_misura(busy_provider, tmp_path: Path) -> None:
    url, seen = busy_provider
    send = httpx.Client.send
    with paced("127.0.0.1", tmp_path / "turno", 0.05) as pace, httpx.Client(trust_env=False) as client:
        assert client.get(url).status_code == 200
        assert client.get(url).status_code == 200
    assert seen == [429, 200, 200] and pace.refused == 1 and pace.waited > 0
    assert httpx.Client.send is send, "fuori dal blocco non resta niente"


def test_gli_altri_indirizzi_non_aspettano(busy_provider, tmp_path: Path) -> None:
    url, _ = busy_provider
    with paced("altrove.example", tmp_path / "turno", 60) as pace, httpx.Client(trust_env=False) as client:
        assert client.get(url).status_code == 429
    assert pace.waited == 0 and not (tmp_path / "turno").exists()


def test_una_differenza_e_provata_solo_se_l_intervallo_non_contiene_lo_zero() -> None:
    first = {f"i{n}": 0.5 for n in range(20)}
    alone = {name: name for name in first}
    better = paired_difference(first, {name: 0.6 for name in first}, alone)
    noise = paired_difference(first, {name: 0.5 + (0.2 if n % 2 else -0.2) for n, name in enumerate(first)}, alone)
    assert better and better["proven"] and better["difference"] == 0.1
    assert noise and not noise["proven"] and noise["low"] < 0 < noise["high"]


def test_due_racconti_dello_stesso_processo_sono_una_prova_sola() -> None:
    first, second = {"a": 0.0, "b": 0.0}, {"a": 1.0, "b": 1.0}
    assert paired_difference(first, second, {"a": "x", "b": "x"}) is None


def test_i_numeri_pubblicati_su_pet_si_ritrovano() -> None:
    """Neuberger et al. (2024), 3 esempi: 0,73 menzioni e 0,91 relazioni con Claude 3 Opus."""
    from tests.evals.kdb.published import rescore

    try:
        base = corpus.dataset_dir("llm-process-generation")
    except corpus.DatasetMissing:
        pytest.skip("dataset non scaricato: scripts/fetch_datasets.py llm-process-generation")
    lines = (base / "res/data/pet/all.new.jsonl").read_text(encoding="utf-8").splitlines()
    documents = {document["id"]: document for document in map(json.loads, lines)}
    rows = json.loads((RESULTS / "published" / "pet.json").read_text(encoding="utf-8"))
    for task, published in (("pet-md", 0.73), ("pet-re", 0.91)):
        row = next(r for r in rows if r["task"] == task and r["shots"] == 3 and "opus" in r["model"])
        found = sum(rescore(base / row["file"], documents, task).values(), Counts())
        assert found.f1 == pytest.approx(published, abs=0.01)


def _live(monkeypatch, target: Path, reason: str) -> None:
    """`run_one` con un prodotto finto che fallisce sempre per `reason`, ma ha scritto un piano."""
    from tests.evals.l1_golden import product_run

    result = SimpleNamespace(ok=False, reason_code="compilation_failed", reason=reason, status="failed", metrics={}, conformance_repairs=0)
    snapshot = SimpleNamespace(process_understanding={"title": "piano"})
    monkeypatch.setattr(product_run, "run_product", lambda case: SimpleNamespace(result=result, snapshot=snapshot, canvas_xml=None))
    monkeypatch.setattr(live, "_test_model", lambda: nullcontext(("nessuno", SimpleNamespace(waited=0.0))))
    monkeypatch.setattr(live, "_usage", lambda payer: {})
    live.run_one("pmo:01", target)


def test_un_modello_che_non_risponde_non_e_un_esito_del_prodotto(monkeypatch, tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="non congelato"):
        _live(monkeypatch, tmp_path / "a.json", "descrizione: SpendCapReached: tetto giornaliero")
    assert not list(tmp_path.iterdir())


def test_un_disegno_fallito_si_congela_col_suo_piano(monkeypatch, tmp_path: Path) -> None:
    _live(monkeypatch, tmp_path / "a.json", "La compilazione non e' riuscita")
    row = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))
    assert (row["plan"], row["xml"], len(row["failures"])) == ({"title": "piano"}, None, live.ATTEMPTS)
    assert "compilation_failed" in row["error"]
