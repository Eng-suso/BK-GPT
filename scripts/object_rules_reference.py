"""Le regole fra oggetti calcolate una seconda volta, in SQL, senza i motori di DeliR.

Legge gli eventi e i legami dal file e scrive una domanda per ogni forma di regola: dalla risposta escono gli oggetti in
violazione. ``check`` li confronta uno per uno con quelli di DeliR (``docs/vpt/bench-oc/object-rules.json``).

    .venv/bin/python -m scripts.object_rules_reference check

Il confronto e' esatto: ogni oggetto che DeliR dice in violazione lo e' per SQL, e ogni violazione di SQL che DeliR non
dichiara deve essere fra i suoi «non si puo' sapere», contati per motivo. SQL non sa di estrazioni tagliate e pari orari.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sqlite3
import sys
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "docs" / "vpt" / "bench-oc" / "object-rules.json"

SCHEMA = """
CREATE TABLE event(id INTEGER PRIMARY KEY, activity TEXT, start REAL, end REAL, person TEXT);
CREATE TABLE touch(event INTEGER, type TEXT, object TEXT, PRIMARY KEY(event, type, object)) WITHOUT ROWID;
CREATE TABLE link(a_type TEXT, a TEXT, b_type TEXT, b TEXT, PRIMARY KEY(a_type, b_type, a, b)) WITHOUT ROWID;
CREATE TABLE value(type TEXT, object TEXT, name TEXT, number REAL);
"""


@dataclass
class Log:
    #: (attività, inizio, fine, persona, [(tipo, codice)]) con le date in secondi.
    events: list[tuple[str, float, float, str, list[tuple[str, str]]]]
    #: I legami scritti: ((tipo, codice), (tipo, codice)).
    links: list[tuple[tuple[str, str], tuple[str, str]]] = field(default_factory=list)
    #: (tipo, codice, colonna, numero)
    values: list[tuple[str, str, str, float]] = field(default_factory=list)


def database(log: Log) -> sqlite3.Connection:
    base = sqlite3.connect(":memory:")
    base.executescript(SCHEMA)
    base.executemany("INSERT INTO event VALUES (?,?,?,?,?)", ((at, a, s, e, p) for at, (a, s, e, p, _) in enumerate(log.events)))
    base.executemany("INSERT OR IGNORE INTO touch VALUES (?,?,?)", ((at, *one) for at, event in enumerate(log.events) for one in event[4]))
    base.executemany("INSERT INTO value VALUES (?,?,?,?)", log.values)
    for (kind, code), (there, other) in log.links:
        if kind != there:
            base.execute("INSERT OR IGNORE INTO link VALUES (?,?,?,?)", (kind, code, there, other))
            base.execute("INSERT OR IGNORE INTO link VALUES (?,?,?,?)", (there, other, kind, code))
    base.execute("CREATE INDEX touch_object ON touch(type, object, event)")
    base.execute("CREATE INDEX value_object ON value(type, object, name)")
    return base


def derive_links(base: sqlite3.Connection, one: str, other: str) -> None:
    """I legami fra due tipi che il file non scrive: eventi che toccano un solo oggetto di uno dei due."""
    if base.execute("SELECT 1 FROM link WHERE a_type=? AND b_type=? LIMIT 1", (one, other)).fetchone():
        return
    for a, b in ((one, other), (other, one)):
        base.execute("""
            WITH size AS (SELECT event, SUM(type=:a) AS ones, SUM(type=:b) AS others FROM touch WHERE type IN (:a,:b) GROUP BY event)
            INSERT OR IGNORE INTO link
            SELECT DISTINCT :a, x.object, :b, y.object FROM size JOIN touch x ON x.event=size.event AND x.type=:a
            JOIN touch y ON y.event=size.event AND y.type=:b WHERE MIN(ones, others)=1""", {"a": a, "b": b})


#: Le tabelle di una regola: gli oggetti con una storia, i loro passi, i collegati.
COMMON = """
DROP TABLE IF EXISTS mine; DROP TABLE IF EXISTS theirs; DROP TABLE IF EXISTS near;
CREATE TEMP TABLE mine AS SELECT t.object, e.* FROM touch t JOIN event e ON e.id=t.event WHERE t.type={own};
CREATE TEMP TABLE theirs AS SELECT t.object, e.* FROM touch t JOIN event e ON e.id=t.event WHERE t.type={linked};
CREATE TEMP TABLE near AS SELECT a AS object, b AS code FROM link WHERE a_type={own} AND b_type={linked};
CREATE INDEX mine_steps ON mine(object, activity); CREATE INDEX theirs_steps ON theirs(object, activity); CREATE INDEX near_of ON near(object);
"""
_CLOSED = "EXISTS (SELECT 1 FROM mine c WHERE c.object={0} AND c.activity IN (SELECT value FROM json_each(:closing)))"

QUERIES: dict[str, str] = {
    "before_every": """
        SELECT f.object FROM (SELECT object, MIN(start) AS moment FROM mine WHERE activity=:other GROUP BY object) f
        WHERE EXISTS (SELECT 1 FROM near n WHERE n.object=f.object AND NOT EXISTS (
            SELECT 1 FROM theirs s WHERE s.object=n.code AND s.activity=:step AND s.end<f.moment))""",
    "before_any": """
        SELECT f.object FROM (SELECT object, MIN(start) AS moment FROM mine WHERE activity=:other GROUP BY object) f
        WHERE NOT EXISTS (SELECT 1 FROM near n JOIN theirs s ON s.object=n.code WHERE n.object=f.object AND s.activity=:step AND s.end<f.moment)""",
    "after_every": """
        SELECT DISTINCT m.object FROM mine m JOIN near n ON n.object=m.object WHERE m.activity=:step AND NOT EXISTS (
            SELECT 1 FROM theirs s WHERE s.object=n.code AND s.activity=:other AND s.end>m.end AND (:within IS NULL OR s.end<=m.end+:within))""",
    "after_any": """
        SELECT DISTINCT m.object FROM mine m WHERE m.activity=:step AND NOT EXISTS (
            SELECT 1 FROM near n JOIN theirs s ON s.object=n.code WHERE n.object=m.object AND s.activity=:other AND s.end>m.end
            AND (:within IS NULL OR s.end<=m.end+:within))""",
    "different_people": """
        SELECT DISTINCT m.object FROM mine m JOIN near n ON n.object=m.object JOIN theirs s ON s.object=n.code
        WHERE m.activity=:step AND s.activity=:other AND m.id<>s.id AND m.person<>'' AND m.person=s.person""",
    "not_together": """
        SELECT DISTINCT m.object FROM mine m JOIN near n ON n.object=m.object JOIN theirs s ON s.object=n.code
        WHERE m.activity=:step AND s.activity=:other""",
    # Aperto: un inizio, e nessuna fine fra l'ultimo inizio e il passo.
    "not_while_linked": """
        SELECT DISTINCT m.object FROM mine m JOIN near n ON n.object=m.object WHERE m.activity=:step AND EXISTS (
            SELECT 1 FROM theirs o WHERE o.object=n.code AND o.activity=:other AND o.end<=m.start AND NOT EXISTS (
                SELECT 1 FROM theirs c WHERE c.object=n.code AND c.activity=:until AND c.end>o.end AND c.end<m.start))""",
    "not_while": """
        SELECT DISTINCT m.object FROM mine m WHERE m.activity=:step AND EXISTS (
            SELECT 1 FROM mine o WHERE o.object=m.object AND o.activity=:other AND o.end<=m.start AND NOT EXISTS (
                SELECT 1 FROM mine c WHERE c.object=m.object AND c.activity=:until AND c.end>o.end AND c.end<m.start))""",
    "linked_count": """
        SELECT object FROM (SELECT o.object, (SELECT COUNT(*) FROM near n WHERE n.object=o.object) AS many FROM (SELECT DISTINCT object FROM mine) o)
        WHERE many>COALESCE(:most, 1e9) OR (many<COALESCE(:least, 0) AND """ + _CLOSED.format("object") + ")",
    "linked_count_step": """
        SELECT DISTINCT object FROM (SELECT m.object, (SELECT COUNT(*) FROM touch t WHERE t.event=m.id AND t.type=:linked) AS many
            FROM mine m WHERE m.activity=:step) WHERE many>COALESCE(:most, 1e9) OR many<COALESCE(:least, 0)""",
    "with_all": """
        SELECT DISTINCT m.object FROM mine m JOIN near n ON n.object=m.object WHERE m.activity=:step
        AND NOT EXISTS (SELECT 1 FROM touch t WHERE t.event=m.id AND t.type=:linked AND t.object=n.code)""",
    # Solo dove ogni importo c'e' ed e' uno.
    "linked_amount": """
        SELECT object FROM (
            SELECT o.object, (SELECT MIN(number) FROM value v WHERE v.type=:own AND v.object=o.object AND v.name=:column) AS own,
                (SELECT SUM(one) FROM (SELECT MIN(number) AS one FROM near n JOIN value v ON v.type=:linked AND v.object=n.code AND v.name=:linked_column
                    WHERE n.object=o.object GROUP BY n.code)) AS total
            FROM (SELECT DISTINCT object FROM mine) o
            WHERE (SELECT COUNT(DISTINCT number) FROM value v WHERE v.type=:own AND v.object=o.object AND v.name=:column)=1
            AND EXISTS (SELECT 1 FROM near n WHERE n.object=o.object)
            AND NOT EXISTS (SELECT 1 FROM near n WHERE n.object=o.object AND (
                SELECT COUNT(DISTINCT number) FROM value v WHERE v.type=:linked AND v.object=n.code AND v.name=:linked_column)<>1))
        WHERE (:total IN ('at_most','equal') AND total-own>MAX(ABS(own)*:slack, 0.005))
        OR (:total IN ('at_least','equal') AND own-total>MAX(ABS(own)*:slack, 0.005) AND """ + _CLOSED.format("object") + ")",
}


def violations(base: sqlite3.Connection, rule: Mapping[str, Any], *, own: str, closing: Iterable[str]) -> set[str]:
    """Gli oggetti che violano la regola (la stessa forma che si salva, con ``object_type`` e ``linked``)."""
    linked = rule.get("linked") or {}
    kind = rule["kind"]
    if kind in ("before", "after"):
        kind += "_every" if linked.get("every", True) else "_any"
    elif kind == "not_while" and linked:
        kind += "_linked"
    elif kind == "linked_count" and rule.get("step"):
        kind += "_step"
    if linked:
        derive_links(base, own, linked["type"])
    amount = rule.get("amount") or {}
    names = {name: "'" + str(value).replace("'", "''") + "'" for name, value in (("own", own), ("linked", linked.get("type")))}
    base.executescript(COMMON.format(**names))
    return {code for (code,) in base.execute(QUERIES[kind], {
        "own": own, "linked": linked.get("type"), "step": rule.get("step"), "other": rule.get("other"), "until": rule.get("until"),
        "within": rule["within_days"] * 86_400 if rule.get("within_days") else None, "least": rule.get("minimum"), "most": rule.get("times"),
        "closing": json.dumps(list(closing)), "column": amount.get("column"), "linked_column": amount.get("linked_column"),
        "total": amount.get("total"), "slack": amount.get("tolerance_percent", 0) / 100,
    })}


# --------------------------------------------------------------------------- #
# I log veri
# --------------------------------------------------------------------------- #


def _seconds(text: str) -> float:
    from datetime import datetime

    return datetime.fromisoformat(text).timestamp()


def read_ocel_tables(path: Path) -> Log:
    """OCEL 2.0 in SQLite: una tabella per ogni tipo di evento, i nomi in ``event_map_type``."""
    source = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    touched: dict[str, dict[tuple[str, str], None]] = {}
    for event, kind, code in source.execute("SELECT r.ocel_event_id, o.ocel_type, o.ocel_id FROM event_object r JOIN object o ON o.ocel_id=r.ocel_object_id"):
        touched.setdefault(event, {})[kind, code] = None
    log = Log([])
    rows: dict[str, tuple[str, float]] = {}
    for name, table in source.execute("SELECT ocel_type, ocel_type_map FROM event_map_type").fetchall():
        rows |= {code: (name, _seconds(when)) for code, when in source.execute(f'SELECT ocel_id, ocel_time FROM "event_{table}"')}  # noqa: S608 - nomi del dataset verificato
    # L'ordine e' quello della tabella degli eventi: conta per due eventi nello stesso secondo.
    for (code,) in source.execute("SELECT ocel_id FROM event ORDER BY rowid"):
        name, when = rows[code]
        log.events.append((name, when, when, "", list(touched.get(code, ()))))
    kinds = dict(source.execute("SELECT ocel_id, ocel_type FROM object"))
    log.links = [((kinds[one], one), (kinds[other], other)) for one, other in source.execute("SELECT ocel_source_id, ocel_target_id FROM object_object") if one in kinds and other in kinds]
    source.close()
    return log


def read_ocel(path: Path) -> Log:
    if path.suffix == ".sqlite":
        return read_ocel_tables(path)
    data = json.loads(path.read_bytes())
    kind = {one["id"]: one["type"] for one in data["objects"]}
    log = Log([])
    for one in data["events"]:
        when = _seconds(one["time"])
        person = next((str(a["value"]) for a in one.get("attributes", ()) if a["name"] == "resource"), "")
        log.events.append((one["type"], when, when, person, [(kind[r["objectId"]], r["objectId"]) for r in one["relationships"] if r["objectId"] in kind]))
    for one in data["objects"]:
        log.links += [((one["type"], one["id"]), (kind[r["objectId"]], r["objectId"])) for r in one.get("relationships", ()) if r["objectId"] in kind]
        for attribute in one.get("attributes", ()):
            try:
                log.values.append((one["type"], one["id"], f"{one['type']} · {attribute['name']}", float(attribute["value"])))
            except ValueError:
                continue
    return log


def read_xes(path: Path, case: str, objects: Mapping[str, str], resource: str) -> Log:
    """Un XES con un caso solo: gli altri oggetti stanno in attributi del caso o dell'evento."""
    from xml.etree.ElementTree import iterparse

    log = Log([])
    around: dict[str, str] = {}
    for _, node in iterparse(gzip.open(path) if path.suffix == ".gz" else path):  # type: ignore[arg-type]  # noqa: S314 - dataset pubblico con impronta verificata
        tag = node.tag.rpartition("}")[2]
        if tag not in ("event", "trace"):
            continue
        if tag == "event":
            node.set("held", json.dumps({one.get("key"): one.get("value") for one in node}))
            for one in list(node):
                node.remove(one)
            continue
        around = {f"case:{one.get('key')}": one.get("value", "") for one in node if one.tag.rpartition("}")[2] != "event"}
        for event in node:
            if event.tag.rpartition("}")[2] != "event":
                continue
            values = around | json.loads(event.get("held", "{}"))
            when = _seconds(values["time:timestamp"])
            touched = [(case, values[case]), *((name, values[column]) for name, column in objects.items() if values.get(column))]
            log.events.append((values["concept:name"], when, when, values.get(resource, ""), touched))
        node.clear()
    return log


def _delir(content: Path, item: Mapping[str, Any]) -> tuple[dict[str, Any], float]:
    """Gli esiti di DeliR, oggetto per oggetto. L'unico posto che lo chiama."""
    from backend.eventlog import questions
    from backend.eventlog.mapping import ColumnMapping, apply_mapping
    from backend.eventlog.object_rules import Views
    from backend.eventlog.readers import read_table
    from backend.eventlog.rules import Rule
    from backend.eventlog.workbench import Prepared

    table = read_table(content.name, content.read_bytes())
    mapping = ColumnMapping.model_validate(item["mapping"])
    prepared = Prepared(table, mapping, *apply_mapping(table, mapping))
    rules = [Rule(**one["rule"]) for one in item["rules"]]
    began = time.monotonic()
    report = questions.check_rules(prepared, rules=rules, closed_by=item["closed_by"], endings=item.get("endings", {}))
    seconds = time.monotonic() - began
    views = Views(prepared, item["closed_by"], item.get("endings", {}))
    answers: dict[str, Any] = {}
    for one, rule, result in zip(item["rules"], rules, report.results, strict=True):
        if result.problem:
            raise SystemExit(f"{one['name']}: {result.problem}")
        found: dict[str, dict[str, Any]] = {"violated": {}, "unknown": {}}
        for code, verdict in views.verdicts(rule):
            if verdict.outcome in found:
                found[verdict.outcome][code] = verdict.reason
        answers[one["name"]] = {"counts": result.counts, **found}
    return answers, seconds


def check(only: list[str], write: bool) -> int:
    sys.path.insert(0, str(ROOT))
    from scripts.fetch_datasets import dataset_path, load_manifest

    config = json.loads(RULES.read_text(encoding="utf-8"))
    wrong = 0
    for item in config["logs"]:
        if only and item["name"] not in only:
            continue
        started = time.monotonic()
        path = dataset_path(load_manifest()[item["dataset"]]) / item["file"]
        case = item["mapping"]["case_id"][0]
        log = read_xes(path, case, item["objects"], item["mapping"]["resource"]) if path.suffix == ".xes" else read_ocel(path)
        base = database(log)
        del log
        print(f"{item['name']}: file letto da SQL in {time.monotonic() - started:.0f} s", flush=True)
        delir, seconds = _delir(path, item)
        print(f"{item['name']}: {len(item['rules'])} regole in {seconds:.1f} s", flush=True)
        for one in item["rules"]:
            own = one["rule"].get("object_type") or case
            closing = item.get("endings", {}).get(own) or item["closed_by"]
            theirs = violations(base, one["rule"], own=own, closing=closing)
            mine = delir[one["name"]]
            extra, unsaid = mine["violated"].keys() - theirs, theirs - mine["violated"].keys() - mine["unknown"].keys()
            doubts: dict[str, int] = {}
            for code in theirs & mine["unknown"].keys():
                doubts[mine["unknown"][code]] = doubts.get(mine["unknown"][code], 0) + 1
            wrong += bool(extra or unsaid)
            one["result"] = {"counts": mine["counts"], "sql": len(theirs), "in_doubt": doubts, "different": len(extra) + len(unsaid)}
            print(f"  {one['name']}: {one['result']}", *(sorted(extra)[:3] + sorted(unsaid)[:3]), flush=True)
    if write:
        RULES.write_text(json.dumps(config, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("nessuna differenza" if not wrong else f"{wrong} regole con differenze")
    return 1 if wrong else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("command", choices=["check"])
    parser.add_argument("only", nargs="*")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    sys.exit(check(args.only, args.write))
