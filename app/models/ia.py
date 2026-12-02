"""Consumo de IA generativa, chamada a chamada."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import UUIDPk


class UsoIA(UUIDPk, Base):
    """Uma chamada à IA e o que ela custou.

    **Não guarda prompt nem resposta**: só números. O conteúdo de uma sessão
    vive cifrado na transcrição; aqui ficaria em claro, e para medir custo não
    é preciso.
    """

    __tablename__ = "uso_ia"

    ocorrido_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    #: A sessão de atendimento a que o uso pertence, quando há uma.
    sessao_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("sessoes.id", ondelete="SET NULL")
    )
    #: Para que foi a chamada (``teste``, ``resumo_sessao``...). Texto livre
    #: curto, usado como rótulo de métrica.
    finalidade: Mapped[str] = mapped_column(String(40), nullable=False)
    provedor: Mapped[str] = mapped_column(String(30), nullable=False)
    modelo: Mapped[str] = mapped_column(String(80), nullable=False)
    tokens_entrada: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    tokens_entrada_cache: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    tokens_saida: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    custo_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False, server_default="0")
    sucesso: Mapped[bool] = mapped_column(Boolean, nullable=False)
    duracao_ms: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        Index("ix_uso_ia_ocorrido_em", "ocorrido_em"),
        Index("ix_uso_ia_sessao_id", "sessao_id"),
    )
