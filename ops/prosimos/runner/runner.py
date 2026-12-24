"""Runner Prosimos di DeliR: Prosimos 2.x dietro la stessa API che l'adapter usa oggi.

Sostituisce il microservizio upstream patchato (Prosimos 1.2.6, Python 3.9):
vedi docs/simulation-prosimos-2x-spike.md per il perche'.

API, compatibile con ``backend/simulation/prosimos_adapter.py``:

- ``POST /api/simulate`` (multipart): ``modelFile``, ``simScenarioFile``,
  ``numProcesses``, ``startDate`` e, in piu', ``seed`` opzionale. Risponde con
  ``ResourceUtilization``, ``IndividualTaskStatistics``,
  ``OverallScenarioStatistics`` (stringhe JSON, come upstream), ``StatsFilename``,
  ``LogsFilename``, e ``Seed`` / ``EngineVersion`` / ``ArrivalBands`` / ``ArrivalMonths``. Se lo
  scenario porta ``delir_arrival_bands``, gli arrivi li genera il runner per
  fascia oraria (``arrival_bands.py``).
- ``GET /api/simulationFile?fileName=...``: il CSV prodotto da un run.
- ``GET /health``: versioni di motore e runtime.

Protezioni: ``RUNNER_API_TOKEN`` (se impostato, ``Authorization: Bearer`` su
``/api/*``), ``RUNNER_MAX_UPLOAD_BYTES`` (413 oltre), ``RUNNER_RUN_TIMEOUT_SECONDS``
(504 oltre, worker libero). ``inlineLog=1`` mette il log in ``EventLogCsv``.

Il seed. Prosimos usa ``random`` e ``numpy.random`` globali e non ne espone uno.
Il runner li inizializza a ogni richiesta: con il seed ricevuto, oppure con uno
nuovo che restituisce. Cosi' ogni run, anche senza seed, si puo' rifare uguale.
Serve anche per un motivo meno ovvio: i worker gunicorn nascono per fork e
ereditano lo stesso stato casuale, quindi senza reinizializzazione due run in
worker diversi produrrebbero lo stesso campione. Un worker sync serve una
richiesta alla volta, quindi lo stato globale non e' condiviso fra run.
"""

from __future__ import annotations

import contextlib
import csv
import json
import os
import random
import re
import secrets
import shutil
import signal
import sys
import tempfile
import threading
import time
from datetime import datetime
from importlib.metadata import version
from io import StringIO
from pathlib import Path

import numpy
import pandas
import pytz
from flask import Flask, jsonify, request, send_file
from werkzeug.exceptions import HTTPException
from prosimos.exceptions import (
    InvalidBpmnModelException,
    InvalidLogFileException,
    InvalidSimScenarioException,
)
from prosimos.simulation_engine import SimBPMEnv, execute_full_process, run_simulation
from prosimos.simulation_properties_parser import parse_datetime
from prosimos.simulation_setup import SimDiffSetup

import batch_schedule
import duration_windows
from arrival_bands import ATTRIBUTE_SECTION, MONTHS_SECTION, SECTION, arrival_plan, band_label, parse_months, weekly_intervals

DATA_DIR = Path(os.environ.get("RUNNER_DATA_DIR", tempfile.gettempdir())) / "delir-prosimos"
# I file restano quanto basta all'adapter per scaricarli subito dopo il run.
FILE_TTL_SECONDS = int(os.environ.get("RUNNER_FILE_TTL_SECONDS", "3600"))
MAX_CASES = int(os.environ.get("RUNNER_MAX_CASES", "100000"))
MAX_SEED = 2**32 - 1
# BPMN e scenario insieme: oltre questo e' un errore o un abuso, non un processo.
MAX_UPLOAD_BYTES = int(os.environ.get("RUNNER_MAX_UPLOAD_BYTES", str(20 * 1024 * 1024)))
# Un run che supera il tempo libera il worker: altrimenti resta occupato fino al
# timeout di gunicorn anche dopo che l'app ha gia' dato il run per fallito. Sotto
# i 900 s dell'app (PROSIMOS_TIMEOUT_SECONDS): il motivo arriva prima del timeout HTTP.
RUN_TIMEOUT_SECONDS = float(os.environ.get("RUNNER_RUN_TIMEOUT_SECONDS", "870"))
_FILE_NAME = re.compile(r"^(stats|logs)_[A-Za-z0-9_]+\.csv$")
_INPUT_ERRORS = (InvalidBpmnModelException, InvalidLogFileException, InvalidSimScenarioException)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES


class BadRequest(ValueError):
    """Input del chiamante non valido: 400 con il motivo."""


class RunTimeout(RuntimeError):
    """Il run ha superato ``RUN_TIMEOUT_SECONDS``."""


def _api_token() -> str:
    """Token condiviso con l'app; vuoto = nessun controllo (solo rete interna)."""
    return os.environ.get("RUNNER_API_TOKEN", "")


@app.before_request
def _require_token():
    token = _api_token()
    if not token or request.path == "/health":
        return None
    header = request.headers.get("Authorization", "")
    supplied = header[7:].strip() if header.casefold().startswith("bearer ") else ""
    if not supplied or not secrets.compare_digest(supplied.encode(), token.encode()):
        return jsonify({"success": False, "errorMessage": "token mancante o non valido"}), 401
    return None


@app.errorhandler(413)
def _too_large(_exc):
    return jsonify({"success": False, "errorMessage": f"richiesta oltre {MAX_UPLOAD_BYTES} byte"}), 413


@contextlib.contextmanager
def _deadline(seconds: float):
    """Interrompe il run oltre ``seconds`` (SIGALRM: worker sync, thread principale)."""
    usable = seconds > 0 and hasattr(signal, "SIGALRM") and threading.current_thread() is threading.main_thread()
    if not usable:
        yield
        return

    def _expired(_signum, _frame):
        raise RunTimeout(f"la simulazione ha superato {seconds:g} secondi")

    previous = signal.signal(signal.SIGALRM, _expired)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def engine_version() -> str:
    return version("prosimos")


def _seed_everything(seed: int) -> None:
    random.seed(seed)
    numpy.random.seed(seed)


def _parse_seed(raw: str | None) -> int:
    if raw is None or raw == "":
        return secrets.randbelow(MAX_SEED + 1)
    try:
        seed = int(raw)
    except ValueError as exc:
        raise BadRequest(f"seed non e' un intero: {raw!r}") from exc
    if not 0 <= seed <= MAX_SEED:
        raise BadRequest(f"seed fuori da 0..{MAX_SEED}: {seed}")
    return seed


def _parse_cases(raw: str | None) -> int:
    try:
        cases = int(raw or "")
    except ValueError as exc:
        raise BadRequest(f"numProcesses non e' un intero: {raw!r}") from exc
    if not 1 <= cases <= MAX_CASES:
        raise BadRequest(f"numProcesses fuori da 1..{MAX_CASES}: {cases}")
    return cases


def _stats_section_json(section: str) -> str:
    # Stessa conversione del microservizio upstream: la prima riga e' il titolo.
    return pandas.read_csv(StringIO(section), skiprows=1).to_json(orient="records")


def split_stats(contents: str) -> tuple[str, str, str]:
    """Le tre sezioni del CSV di statistiche, come JSON per record."""
    sections = contents.split('\n""\n')
    if len(sections) != 4:
        raise RuntimeError(f"statistiche Prosimos inattese: {len(sections)} sezioni invece di 4")
    _, resources, tasks, overall = sections
    return _stats_section_json(resources), _stats_section_json(tasks), _stats_section_json(overall)


def _purge_old_files(now: float | None = None) -> None:
    limit = (now or time.time()) - FILE_TTL_SECONDS
    for path in DATA_DIR.glob("*"):
        try:
            if path.stat().st_mtime >= limit:
                continue
            # Una cartella di lavoro rimasta qui e' di un run interrotto a meta'.
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink()
        except OSError:
            continue


def simulate(model: bytes, scenario: bytes, cases: int, start_date: str | None, seed: int,
             *, inline_log: bool = False) -> dict:
    """Un run di Prosimos con il seed dato; restituisce la risposta dell'API.

    Con ``inline_log`` il log viaggia nella risposta (``EventLogCsv``): con piu'
    repliche del runner un secondo GET puo' finire su un container che il file
    non l'ha.
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    _purge_old_files()
    with tempfile.TemporaryDirectory(dir=DATA_DIR) as work:
        model_path = Path(work) / "model.bpmn"
        scenario_path = Path(work) / "scenario.json"
        model_path.write_bytes(model)
        scenario_path.write_bytes(scenario)
        stats_fd, stats_name = tempfile.mkstemp(prefix="stats_", suffix=".csv", dir=DATA_DIR)
        logs_fd, logs_name = tempfile.mkstemp(prefix="logs_", suffix=".csv", dir=DATA_DIR)
        os.close(stats_fd)
        os.close(logs_fd)
        _seed_everything(seed)
        bands = _arrival_bands(scenario)
        months = _arrival_months(scenario, bands)
        windows = _duration_windows(scenario)
        batches = _batch_schedules(scenario)
        with duration_windows.applied(windows), batch_schedule.applied(batches):
            if bands is None:
                run_simulation(
                    str(model_path),
                    str(scenario_path),
                    total_cases=cases,
                    stat_out_path=stats_name,
                    log_out_path=logs_name,
                    starting_at=start_date,
                    is_event_added_to_log=False,
                )
            else:
                _simulate_with_arrivals(model_path, scenario_path, cases, start_date, bands, _band_attribute(scenario),
                                        stats_name, logs_name, months)
    resources, tasks, overall = split_stats(Path(stats_name).read_text(encoding="utf-8"))
    extra = {"EventLogCsv": Path(logs_name).read_bytes().decode("utf-8")} if inline_log else {}
    return {
        **extra,
        # Doppia codifica come upstream: l'adapter la decodifica gia' cosi'.
        "ResourceUtilization": json.dumps(resources),
        "IndividualTaskStatistics": json.dumps(tasks),
        "OverallScenarioStatistics": json.dumps(overall),
        "StatsFilename": Path(stats_name).name,
        "LogsFilename": Path(logs_name).name,
        "Seed": seed,
        "EngineVersion": engine_version(),
        # Quante fasce degli arrivi il runner ha applicato: l'adapter rifiuta un
        # motore che le ignorerebbe in silenzio.
        "ArrivalBands": 0 if bands is None else len(bands),
        # SIM-08b: i mesi con un ritmo proprio che il runner ha applicato.
        "ArrivalMonths": len(months),
        # SIM-33b: le attivita' con durate per fascia oraria che il runner ha applicato.
        "DurationWindows": len(windows),
        # CORE-M7: le attivita' che il runner ha fatto partire a lotti.
        "BatchSchedules": len(batches),
    }


def _duration_windows(scenario: bytes) -> dict[str, duration_windows.Intervals]:
    return _delir_section(scenario, duration_windows, duration_windows.parse_windows)


def _batch_schedules(scenario: bytes) -> dict[str, batch_schedule.Schedule]:
    return _delir_section(scenario, batch_schedule, batch_schedule.parse_schedules)


def _delir_section(scenario: bytes, patch, parse) -> dict:
    """La sezione DeliR che ``patch`` applica al motore; assente, vuota. Raises: ``BadRequest`` se non e' valida."""
    try:
        payload = json.loads(scenario)
    except ValueError:
        return {}
    raw = payload.get(patch.SECTION) if isinstance(payload, dict) else None
    if raw is None:
        return {}
    try:
        patch.check_engine()
        return parse(raw)
    except (ValueError, KeyError, TypeError) as exc:
        raise BadRequest(f"{patch.SECTION} non valido: {exc}") from exc


def _simulate_with_arrivals(model_path: Path, scenario_path: Path, cases: int, start_date: str | None,
                            bands: list[dict], band_attribute: str | None, stats_name: str, logs_name: str,
                            months: dict[int, float] | None = None) -> None:
    """``run_simulation`` con gli arrivi calcolati dal runner per fascia oraria.

    Con ``fixed_arrival_times`` Prosimos 2.1 esegue il processo ma torna prima
    di scrivere log e statistiche (``run_simpy_simulation``): qui si ripetono
    gli stessi passi di ``run_simulation`` e ``run_simpy_simulation``, scrittura
    compresa.
    """
    setup = SimDiffSetup(str(model_path), str(scenario_path), False, cases)
    start = parse_datetime(start_date, True) if start_date else pytz.utc.localize(datetime.now())
    # Non ``set_starting_datetime``: fuori dal calendario degli arrivi sposta
    # l'inizio al primo arrivo che campiona, e gli istanti calcolati qui da
    # ``start`` finirebbero sfasati di altrettanto (un run da mezzanotte vedeva
    # arrivare i casi la sera). Gli arrivi li decide gia' il piano.
    setup.start_datetime = start
    arrivals, indices = arrival_plan(bands, start, cases, months)
    writer = {"delimiter": ",", "quotechar": '"', "quoting": csv.QUOTE_MINIMAL}
    with open(stats_name, "w", newline="", encoding="utf-8") as stats, \
            open(logs_name, "w", newline="", encoding="utf-8") as logs:
        env = SimBPMEnv(setup, csv.writer(stats, **writer), csv.writer(logs, **writer))
        if band_attribute:
            _label_cases(env, band_attribute, indices)
        execute_full_process(env, arrivals)
        env.log_writer.force_write()
        env.log_info.save_joint_statistics(env)


def _label_cases(env: SimBPMEnv, attribute: str, indices: list[int]) -> None:
    """SIM-33: ogni caso riceve nell'attributo la fascia in cui arriva, poi la sua priorita'.

    Prosimos estrae gli attributi di tutti i casi alla creazione dell'ambiente
    (``CasePrioritisation``) e li condivide con regole, durate e log: si riscrive
    il valore li', prima che parta il primo caso. La priorita' dipende dagli
    attributi, quindi si ricalcola.
    """
    prioritisation = env.case_prioritisation
    for case_id, index in enumerate(indices):
        attributes = prioritisation.all_case_attributes[case_id]
        if attribute not in attributes:
            raise BadRequest(f"{ATTRIBUTE_SECTION}: l'attributo {attribute!r} non e' fra gli attributi del caso")
        attributes[attribute] = band_label(index)
        prioritisation.all_case_priorities[case_id] = prioritisation.prioritisation_rules.get_priority(attributes)


def _band_attribute(scenario: bytes) -> str | None:
    value = json.loads(scenario).get(ATTRIBUTE_SECTION)
    if value is not None and (not isinstance(value, str) or not value):
        raise BadRequest(f"{ATTRIBUTE_SECTION} non valido: serve il nome di un attributo del caso")
    return value


def _arrival_months(scenario: bytes, bands: list[dict] | None) -> dict[int, float]:
    try:
        payload = json.loads(scenario)
    except ValueError:
        return {}
    raw = payload.get(MONTHS_SECTION) if isinstance(payload, dict) else None
    if raw is None:
        return {}
    if bands is None:
        raise BadRequest(f"{MONTHS_SECTION}: il ritmo per mese vale solo con {SECTION}")
    try:
        return parse_months(raw)
    except (ValueError, TypeError, AttributeError) as exc:
        raise BadRequest(f"{MONTHS_SECTION} non valido: {exc}") from exc


def _arrival_bands(scenario: bytes) -> list[dict] | None:
    try:
        payload = json.loads(scenario)
    except ValueError:
        return None  # lo scenario non valido lo segnala Prosimos, con il suo messaggio
    bands = payload.get(SECTION) if isinstance(payload, dict) else None
    if bands is None:
        return None
    try:
        weekly_intervals(bands)
    except (ValueError, KeyError, TypeError) as exc:
        raise BadRequest(f"{SECTION} non valido: {exc}") from exc
    return bands


@app.post("/api/simulate")
def api_simulate():
    try:
        model = request.files.get("modelFile")
        scenario = request.files.get("simScenarioFile")
        if model is None or scenario is None:
            raise BadRequest("servono modelFile e simScenarioFile")
        cases = _parse_cases(request.form.get("numProcesses"))
        seed = _parse_seed(request.form.get("seed"))
        inline_log = request.form.get("inlineLog", "").lower() in {"1", "true"}
        with _deadline(RUN_TIMEOUT_SECONDS):
            result = simulate(model.read(), scenario.read(), cases, request.form.get("startDate") or None, seed,
                              inline_log=inline_log)
    except BadRequest as exc:
        return jsonify({"success": False, "errorMessage": str(exc)}), 400
    except _INPUT_ERRORS as exc:
        return jsonify({"success": False, "errorMessage": str(exc)}), 400
    except RunTimeout as exc:
        app.logger.warning("simulazione interrotta: %s", exc)
        return jsonify({"success": False, "errorMessage": str(exc)}), 504
    except HTTPException:
        raise  # 413 e simili: risposta HTTP di werkzeug, non un errore del motore
    except Exception as exc:  # noqa: BLE001 - il chiamante deve leggere il motivo, non un 500 muto
        app.logger.exception("simulazione fallita")
        return jsonify({"success": False, "errorMessage": f"{type(exc).__name__}: {exc}"}), 500
    return jsonify(result)


@app.get("/api/simulationFile")
def api_simulation_file():
    name = request.args.get("fileName", "")
    if not _FILE_NAME.match(name):
        return jsonify({"success": False, "errorMessage": "fileName non valido"}), 400
    path = DATA_DIR / name
    if not path.is_file():
        return jsonify({"success": False, "errorMessage": "file non trovato o scaduto"}), 404
    return send_file(path, mimetype="text/csv", as_attachment=True, download_name=name)


@app.get("/health")
def health():
    return jsonify({
        "status": "ok",
        "engine": "prosimos",
        "engineVersion": engine_version(),
        "python": sys.version.split()[0],
    })
