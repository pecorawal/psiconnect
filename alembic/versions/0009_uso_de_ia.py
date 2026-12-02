"""Consumo de IA por chamada (custos e créditos).

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-02 18:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "uso_ia",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("ocorrido_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sessao_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("finalidade", sa.String(length=40), nullable=False),
        sa.Column("provedor", sa.String(length=30), nullable=False),
        sa.Column("modelo", sa.String(length=80), nullable=False),
        sa.Column("tokens_entrada", sa.Integer(), server_default="0", nullable=False),
        sa.Column("tokens_entrada_cache", sa.Integer(), server_default="0", nullable=False),
        sa.Column("tokens_saida", sa.Integer(), server_default="0", nullable=False),
        sa.Column("custo_usd", sa.Numeric(12, 6), server_default="0", nullable=False),
        sa.Column("sucesso", sa.Boolean(), nullable=False),
        sa.Column("duracao_ms", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["sessao_id"], ["sessoes.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_uso_ia_ocorrido_em", "uso_ia", ["ocorrido_em"])
    op.create_index("ix_uso_ia_sessao_id", "uso_ia", ["sessao_id"])


def downgrade() -> None:
    op.drop_index("ix_uso_ia_sessao_id", table_name="uso_ia")
    op.drop_index("ix_uso_ia_ocorrido_em", table_name="uso_ia")
    op.drop_table("uso_ia")
