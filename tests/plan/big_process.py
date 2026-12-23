"""Un processo raccontato da molte voci, per i test: cresce con le interviste, come quelli veri."""

from backend.process_understanding import ProcessUnderstanding


def _edges(path: list[str], decisions: list[dict]) -> list[dict]:
    """I passaggi del piano: la strada maestra, e da ogni decisione un flusso per esito."""
    outcomes = {decision["id"]: decision["outcome_details"] for decision in decisions}
    pairs = [(source, target, "") for source, target in zip(path, path[1:], strict=False) if source not in outcomes]
    pairs += [(source, outcome["target_ref"], outcome["label"]) for source in outcomes for outcome in outcomes[source]]
    return [
        {"id": f"edge_{index}", "source_id": source, "target_id": target, "label": label, "condition": label or None}
        for index, (source, target, label) in enumerate(pairs)
    ]


def interviews(voices: int, steps_each: int = 15, roles_each: int = 5) -> ProcessUnderstanding:
    """Un P2P raccontato da `voices` persone, ognuna con i suoi ruoli e i suoi passaggi."""
    actors, lanes, steps, path, decisions = [], [], [], [], []
    for voice in range(voices):
        for role in range(roles_each):
            actor = f"v{voice}_r{role}"
            actors.append({"id": actor, "label": f"Ruolo {role} voce {voice}", "kind": "role"})
            lanes.append({"id": f"l_{actor}", "label": f"Ruolo {role} voce {voice}", "pool_id": "azienda", "actor_ids": [actor]})
        ids = [f"v{voice}_s{index}" for index in range(steps_each)]
        steps += [
            {"id": step, "label": f"Registrare la pratica {index} di {voice}", "actor_ids": [f"v{voice}_r{index % roles_each}"]}
            for index, step in enumerate(ids)
        ]
        decision = f"v{voice}_d"
        decisions.append({
            "id": decision, "label": f"Importo {voice} sopra soglia?", "outcomes": ["Sì", "No"],
            "outcome_details": [
                {"id": f"{decision}a", "label": "Sì", "target_ref": ids[-1]},
                {"id": f"{decision}b", "label": "No, da rivedere", "target_ref": ids[2]},
            ],
        })
        path += [*ids[:-1], decision, ids[-1]]
    events = [{"id": "inizio", "label": "Fabbisogno rilevato", "type": "start"}, {"id": "fine", "label": "Fornitore pagato", "type": "end"}]
    return ProcessUnderstanding.model_validate({
        # Come la sintesi: c'e' una struttura, anche quando non si e' deciso niente.
        "structure": {},
        "title": "P2P", "actors": actors, "events": events, "flow_edges": _edges(["inizio", *path, "fine"], decisions), "steps": steps, "decisions": decisions, "main_success_path": path,
        "bpmn_topology": {
            "pools": [{"id": "azienda", "label": "Mecnova", "actor_ids": [actor["id"] for actor in actors]}],
            "lanes": lanes,
        },
    })


_PURCHASE = [
    ("Raccogliere la richiesta", [
        ("Richiedente", "Descrivere il fabbisogno"), ("Richiedente", "Compilare la richiesta d'acquisto"),
        ("Responsabile di reparto", "Verificare il budget"), ("Responsabile di reparto", "Approvare la richiesta"),
        ("Acquisti", "Controllare i dati della richiesta"), ("Acquisti", "Assegnare il compratore")]),
    ("Scegliere il fornitore", [
        ("Acquisti", "Consultare l'elenco fornitori"), ("Acquisti", "Chiedere le offerte"),
        ("Fornitori", "Inviare l'offerta"), ("Acquisti", "Confrontare le offerte"),
        ("Ufficio tecnico", "Valutare le caratteristiche tecniche"), ("Acquisti", "Negoziare le condizioni"),
        ("Direzione", "Autorizzare la scelta")]),
    ("Emettere l'ordine", [
        ("Acquisti", "Preparare l'ordine"), ("Direzione", "Firmare l'ordine"), ("Acquisti", "Inviare l'ordine al fornitore"),
        ("Fornitori", "Confermare l'ordine"), ("Acquisti", "Registrare la data di consegna"), ("Acquisti", "Sollecitare i ritardi")]),
    ("Ricevere la merce", [
        ("Magazzino", "Accettare la consegna"), ("Magazzino", "Contare i colli"), ("Qualità", "Controllare il materiale"),
        ("Qualità", "Aprire la non conformità"), ("Acquisti", "Concordare il reso"), ("Magazzino", "Registrare il carico")]),
    ("Verificare la fattura", [
        ("Contabilità fornitori", "Registrare la fattura"), ("Contabilità fornitori", "Confrontare fattura, ordine e carico"),
        ("Acquisti", "Chiarire le differenze"), ("Contabilità fornitori", "Sbloccare la fattura")]),
    ("Pagare il fornitore", [
        ("Tesoreria", "Preparare la distinta"), ("Direzione", "Autorizzare il pagamento"),
        ("Tesoreria", "Inviare il bonifico"), ("Contabilità fornitori", "Chiudere la partita")]),
]
_CHOICES = {
    "Verificare il budget": ("Il budget è disponibile?", "Descrivere il fabbisogno"),
    "Confrontare le offerte": ("Le offerte sono complete?", "Chiedere le offerte"),
    "Confrontare fattura, ordine e carico": ("I dati coincidono?", "Registrare la fattura"),
}


def purchase_to_pay() -> ProcessUnderstanding:
    """Un ciclo passivo intero, con i ruoli e le fasi che DeliR ha scelto: quello che vede il consulente."""
    names = [(role, step) for _, steps in _PURCHASE for role, step in steps]
    ids = {step: f"step_{index}" for index, (_, step) in enumerate(names, 1)}
    roles = {role: f"ruolo_{index}" for index, role in enumerate(dict.fromkeys(role for role, _ in names), 1)}
    path, decisions = [], []
    for index, (_, step) in enumerate(names):
        path.append(ids[step])
        if step in _CHOICES:
            question, back = _CHOICES[step]
            decision = f"decision_{len(decisions) + 1}"
            decisions.append({"id": decision, "label": question, "outcomes": ["Sì", "No"], "outcome_details": [
                {"id": f"{decision}_si", "label": "Sì", "target_ref": ids[names[index + 1][1]]},
                {"id": f"{decision}_no", "label": "No", "target_ref": ids[back]},
            ]})
            path.append(decision)
    return ProcessUnderstanding.model_validate({
        "title": "Ciclo passivo",
        "actors": [{"id": actor, "label": role, "kind": "role"} for role, actor in roles.items()],
        "events": [
            {"id": "inizio", "label": "Fabbisogno rilevato", "type": "start"},
            {"id": "fine", "label": "Fornitore pagato", "type": "end"},
        ],
        "steps": [{"id": ids[step], "label": step, "actor_ids": [roles[role]]} for role, step in names],
        "decisions": decisions, "main_success_path": path,
        "flow_edges": _edges(["inizio", *path, "fine"], decisions),
        "structure": {
            "roles": [{"id": actor, "label": role, "actor_ids": [actor]} for role, actor in roles.items()],
            "phases": [
                {"id": f"fase_{index}", "label": label, "step_ids": [ids[step] for _, step in steps]}
                for index, (label, steps) in enumerate(_PURCHASE, 1)
            ],
        },
    })
