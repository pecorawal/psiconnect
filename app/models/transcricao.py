"""Transcrição da sessão: só texto, cifrado (ADR 0003, ADR 0019)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import Timestamps, UUIDPk
from app.models.enums import FalanteTranscricao

#: Fixada na migration (ADR 0017): trocar custa re-embedding de tudo.
DIMENSAO_EMBEDDING = 1536


class Transcricao(UUIDPk, Timestamps, Base):
    """Uma por sessão de atendimento. Metadados em claro, nada do conteúdo."""

    __tablename__ = "transcricoes"

    sessao_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("sessoes.id", ondelete="CASCADE"), unique=True
    )
    provedor: Mapped[str] = mapped_column(String(30), nullable=False)
    modelo: Mapped[str] = mapped_column(String(80), nullable=False)
    idioma: Mapped[str] = mapped_column(String(10), nullable=False, server_default="pt")
    #: Áudio já processado (e descartado), somando os dois participantes.
    audio_processado_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    blocos: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    ultimo_bloco_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    trechos: Mapped[list[TrechoTranscricao]] = relationship(
        back_populates="transcricao",
        cascade="all, delete-orphan",
        order_by="TrechoTranscricao.inicio_ms",
        lazy="raise",
    )


class TrechoTranscricao(UUIDPk, Base):
    """Uma fala. O texto só existe cifrado, com AAD ``transcricao_id|ordem``:
    mover o blob para outra linha (ou outra sessão) faz a leitura falhar."""

    __tablename__ = "trechos_transcricao"

    transcricao_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("transcricoes.id", ondelete="CASCADE"),
        nullable=False,
    )
    #: Sequência de gravação; a leitura ordena por ``inicio_ms``.
    ordem: Mapped[int] = mapped_column(Integer, nullable=False)
    falante: Mapped[FalanteTranscricao] = mapped_column(
        Enum(FalanteTranscricao, name="falante_transcricao", native_enum=True), nullable=False
    )
    #: Milissegundos desde o início da sessão.
    inicio_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    fim_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    texto_cifrado: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    #: Também é dado sensível (há inversão de embeddings): mesmo acesso do texto.
    embedding: Mapped[list[float] | None] = mapped_column(Vector(DIMENSAO_EMBEDDING))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    transcricao: Mapped[Transcricao] = relationship(back_populates="trechos")

    __table_args__ = (
        UniqueConstraint("transcricao_id", "ordem", name="uq_trecho_ordem"),
        Index("ix_trechos_transcricao_inicio", "transcricao_id", "inicio_ms"),
        Index(
            "ix_trechos_transcricao_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    def contexto_aad(self) -> str:
        return f"{self.transcricao_id}|{self.ordem}"
