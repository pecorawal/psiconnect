"""Transcrição da sessão: trechos cifrados e embeddings (ADR 0003, ADR 0019).

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-03 12:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "transcricoes",
        sa.Column("sessao_id", sa.UUID(), nullable=False),
        sa.Column("provedor", sa.String(length=30), nullable=False),
        sa.Column("modelo", sa.String(length=80), nullable=False),
        sa.Column("idioma", sa.String(length=10), server_default="pt", nullable=False),
        sa.Column("audio_processado_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column("blocos", sa.Integer(), server_default="0", nullable=False),
        sa.Column("ultimo_bloco_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "criado_em", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "atualizado_em",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["sessao_id"],
            ["sessoes.id"],
            name=op.f("fk_transcricoes_sessao_id_sessoes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transcricoes")),
        sa.UniqueConstraint("sessao_id", name=op.f("uq_transcricoes_sessao_id")),
    )
    op.create_table(
        "trechos_transcricao",
        sa.Column("transcricao_id", sa.UUID(), nullable=False),
        sa.Column("ordem", sa.Integer(), nullable=False),
        sa.Column(
            "falante",
            sa.Enum("PROFISSIONAL", "PACIENTE", name="falante_transcricao"),
            nullable=False,
        ),
        sa.Column("inicio_ms", sa.Integer(), nullable=False),
        sa.Column("fim_ms", sa.Integer(), nullable=False),
        sa.Column("texto_cifrado", sa.LargeBinary(), nullable=False),
        sa.Column("embedding", pgvector.sqlalchemy.vector.VECTOR(dim=1536), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["transcricao_id"],
            ["transcricoes.id"],
            name=op.f("fk_trechos_transcricao_transcricao_id_transcricoes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trechos_transcricao")),
        sa.UniqueConstraint("transcricao_id", "ordem", name="uq_trecho_ordem"),
    )
    # HNSW com distância de cosseno: a busca semântica da Fase 5.
    op.create_index(
        "ix_trechos_transcricao_embedding",
        "trechos_transcricao",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_index(
        "ix_trechos_transcricao_inicio",
        "trechos_transcricao",
        ["transcricao_id", "inicio_ms"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_trechos_transcricao_inicio", table_name="trechos_transcricao")
    op.drop_index("ix_trechos_transcricao_embedding", table_name="trechos_transcricao")
    op.drop_table("trechos_transcricao")
    op.drop_table("transcricoes")
    # ENUM novo: o drop_table não leva o tipo junto.
    op.execute("DROP TYPE IF EXISTS falante_transcricao")
