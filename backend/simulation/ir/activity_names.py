"""Nomi distinti per le attivita' omonime, nel solo BPMN mandato al motore.

Prosimos scrive nel log e nelle statistiche il nome dell'attivita', non il suo
id: due «Approva» in due punti del processo diventavano una riga sola, con
tempi, code e costi sommati sulla prima. Qui la seconda diventa «Approva (2)».

Va applicato prima delle espansioni (``instances``, ``escalations``,
``variants``): le loro copie sono la stessa attivita' e devono tenerne il nome.
Il disegno, il modello del run e l'abbinamento con un log reale restano con i
nomi del consulente: la' due omonime sono ambigue, e devono restarlo. Il nome
del disegno resta scritto sul task rinominato: serve al confronto con quel log.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from itertools import count

from defusedxml.ElementTree import fromstring as safe_fromstring

from backend.simulation.timers import MODEL_NAME
from backend.simulation.validation import BPMN_MODEL_NS


def distinct_activity_names(bpmn_xml: str) -> str:
    """Il BPMN (gia' normalizzato) con un nome diverso per ogni attivita'.

    La prima nell'ordine del file tiene il suo. Senza omonime restituisce la
    stessa stringa.
    """
    root = safe_fromstring(bpmn_xml)
    tasks = list(root.iter(f"{{{BPMN_MODEL_NS}}}task"))
    # Il log si rilegge senza spazi ai bordi; senza nome il motore scrive l'id.
    names = [(task.get("name") or "").strip() or task.get("id", "") for task in tasks]
    if len(set(names)) == len(names):
        return bpmn_xml
    taken = set(names)
    seen: set[str] = set()
    for task, name in zip(tasks, names, strict=True):
        if name not in seen:
            seen.add(name)
            continue
        distinct = next(free for number in count(2) if (free := f"{name} ({number})") not in taken)
        taken.add(distinct)
        task.set("name", distinct)
        task.set(MODEL_NAME, name)
    ET.register_namespace("", BPMN_MODEL_NS)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")
