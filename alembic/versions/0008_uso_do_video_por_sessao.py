"""Uso do vídeo por sessão (V2).

Minutos estimados de cada participante, calculados no encerramento, e os
participante-minutos medidos pelo provedor, apurados depois pelo worker.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-02 12:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sessoes", sa.Column("minutos_video_profissional", sa.SmallInteger()))
    op.add_column("sessoes", sa.Column("minutos_video_paciente", sa.SmallInteger()))
    op.add_column("sessoes", sa.Column("minutos_video_provedor", sa.Integer()))
    op.add_column("sessoes", sa.Column("uso_video_apurado_em", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("sessoes", "uso_video_apurado_em")
    op.drop_column("sessoes", "minutos_video_provedor")
    op.drop_column("sessoes", "minutos_video_paciente")
    op.drop_column("sessoes", "minutos_video_profissional")
