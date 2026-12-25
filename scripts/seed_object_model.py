"""Mette in un progetto le interviste sintetiche gia' lette, come le lascerebbe il lavoratore delle fonti.

Serve alle prove dal browser: li' il modello linguistico e' spento. L'ultima frase resta da analizzare.

    python -m scripts.seed_object_model <id del progetto>
"""

from __future__ import annotations

import sys
import uuid

from backend.memory import scope
from backend.memory.knowledge_graph import canonical, concepts
from scripts.concept_truth import CASES, ideal


def main(project_id: str) -> None:
    said = ideal(CASES / "officina_ricambi")
    ids = scope.resolve(project_id)
    for source in dict.fromkeys(one.source for one in said):
        mine = [one for one in said if one.source == source]
        written = canonical.write_source_claims(
            consultant_id=ids.consultant_id, client_id=ids.client_id, project_id=ids.project_id,
            workspace_source_id=str(uuid.uuid4()), title=source, content_hash=uuid.uuid4().hex,
            segments=[canonical.SourceSegment(n, f"§{n + 1}", {}) for n in range(len(mine))],
            claims=[canonical.SourceClaim(n, one.text, n, one.quote, True) for n, one in enumerate(mine)],
        )
        concepts.save_reading(ids, {written.claim_ids[n]: one.facts for n, one in enumerate(mine) if one is not said[-1]})


if __name__ == "__main__":
    main(sys.argv[1])
