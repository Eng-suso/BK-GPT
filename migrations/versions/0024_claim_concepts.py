"""Che cosa dice un'affermazione del modello a oggetti (OC-M4).

Revision ID: 0024_claim_concepts
Revises: 0023_memory_erasure
Create Date: 2026-12-25

`kg_claim.concepts`: i fatti che la frase contiene (tipo di oggetto, legame, attivita', stato, regola).
Vuoto finche' nessuno l'ha riletta, `[]` se non ne contiene. Stanno accanto alla frase che li prova:
una fonte cancellata o riletta li porta via con se', senza un'altra tabella da tenere allineata.
La scelta del consulente su un fatto e' una sua affermazione (`created_by = 'consultant'`).
"""

from __future__ import annotations

from alembic import op

revision = "0024_claim_concepts"
down_revision = "0023_memory_erasure"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE kg_claim ADD COLUMN concepts jsonb CHECK (jsonb_typeof(concepts) = 'array')")


def downgrade() -> None:
    # Le scelte del consulente vivono solo in quella colonna: senza, sarebbero frasi senza senso.
    op.execute("DELETE FROM kg_claim WHERE created_by = 'consultant' AND concepts IS NOT NULL")
    op.execute("ALTER TABLE kg_claim DROP COLUMN concepts")
