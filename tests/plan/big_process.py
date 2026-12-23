"""Un processo raccontato da molte voci, per i test: cresce con le interviste, come quelli veri."""

from backend.process_understanding import ProcessUnderstanding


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
    return ProcessUnderstanding.model_validate({
        "title": "P2P", "actors": actors, "steps": steps, "decisions": decisions, "main_success_path": path,
        "bpmn_topology": {
            "pools": [{"id": "azienda", "label": "Mecnova", "actor_ids": [actor["id"] for actor in actors]}],
            "lanes": lanes,
        },
    })
