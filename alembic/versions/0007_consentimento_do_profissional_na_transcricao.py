"""Consentimento do profissional para a transcrição (ADR 0015).

A sessão passa a ter um consentimento por titular: o do paciente (que já
existia e só muda de nome, para não parecer que vale pelos dois) e o do
profissional. A transcrição só roda com os dois.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-30 12:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Valor novo num ENUM existente: o autogenerate não emite. O downgrade não
    # o remove (Postgres não tem DROP VALUE); o IF NOT EXISTS torna o ciclo
    # downgrade/upgrade do CI idempotente.
    op.execute("ALTER TYPE tipo_termo ADD VALUE IF NOT EXISTS 'CONSENT_TRANSCRICAO_PROFISSIONAL'")
    op.alter_column(
        "sessoes", "transcricao_consentida", new_column_name="transcricao_consentida_paciente"
    )
    op.add_column(
        "sessoes",
        sa.Column(
            "transcricao_consentida_profissional",
            sa.Boolean(),
            server_default="false",
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("sessoes", "transcricao_consentida_profissional")
    op.alter_column(
        "sessoes", "transcricao_consentida_paciente", new_column_name="transcricao_consentida"
    )
