"""Le suddivisioni gia' fatte prendono i collegamenti fra i loro processi, senza ripetere la scelta (ADR-002, § 10).

Revision ID: 0059_split_handoffs
Revises: 0058_process_handoffs
Create Date: 2026-12-24

Il piano di ogni parte dice gia' a chi passa il lavoro: una fine ``continues_part_N``, con N il posto
della parte nella scelta. Una coppia che ha gia' una riga non si tocca: puo' averla decisa il consulente.
"""

import json
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "0059_split_handoffs"
down_revision = "0058_process_handoffs"
branch_labels = None
depends_on = None

_ENDING = "continues_part_"


def upgrade() -> None:
    connection = op.get_bind()
    now = datetime.now(UTC).isoformat()
    divided = connection.execute(sa.text(
        "SELECT tenant_id, split_json FROM workspace_processes WHERE split_json IS NOT NULL"
    )).all()
    for tenant, record in divided:
        parts = [part["process_id"] for part in json.loads(record)["parts"]]
        for index, process_id in enumerate(parts):
            plan = connection.execute(sa.text(
                "SELECT r.process_understanding_json FROM workspace_bpmn_reviews r"
                " JOIN workspace_processes p ON p.bpmn_model_id = r.bpmn_model_id WHERE p.id = :id"
            ), {"id": process_id}).scalar()
            for target, event in _handoffs(json.loads(plan or "{}"), len(parts)):
                # L'EXISTS lascia fuori un processo eliminato dopo la scelta.
                connection.execute(sa.text(
                    "INSERT INTO workspace_process_handoffs"
                    " (from_process_id, to_process_id, tenant_id, state, origin, goes_back, events_json, updated_at)"
                    " SELECT CAST(:source AS varchar), p.id, CAST(:tenant AS varchar), 'suggested', 'split', :back, CAST(:events AS text), CAST(:now AS varchar)"
                    " FROM workspace_processes p WHERE p.id = :target AND p.id <> CAST(:source AS varchar)"
                    " ON CONFLICT DO NOTHING"
                ), {
                    "source": process_id, "target": parts[target], "tenant": tenant, "back": target < index,
                    "events": json.dumps([event], ensure_ascii=False), "now": now,
                })


def _handoffs(plan: dict, parts: int) -> list[tuple[int, str]]:
    found = []
    for event in plan.get("events") or []:
        number = str(event.get("id") or "").removeprefix(_ENDING)
        if number != event.get("id") and number.isdecimal() and 1 <= int(number) <= parts and event.get("label"):
            found.append((int(number) - 1, event["label"]))
    return found


def downgrade() -> None:
    """I collegamenti restano: li sa leggere anche la 0058."""
