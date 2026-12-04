"""Transcrição da sessão em blocos (ADR 0003, ADR 0019).

Cada participante envia **o próprio microfone**, em blocos curtos. Aqui o bloco
é transcrito em memória, o texto é cifrado com AES-GCM (AAD
``transcricao_id|ordem``) e o áudio deixa de existir quando a requisição
termina — ele nunca é gravado, nem em fila.

O falante vem de quem enviou: o profissional manda a voz dele, o paciente a
dele. A posição na linha do tempo vem do relógio do servidor (fim do bloco =
recebimento), não do navegador.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import metricas
from app.core.config import Settings
from app.core.cripto import cifrar_texto, decifrar_texto
from app.core.erros import ConsentimentoNecessario, ErroDominio, NaoEncontrado, SessaoNaoDisponivel
from app.core.logging import get_logger
from app.core.tempo import agora_utc
from app.models import (
    FalanteTranscricao,
    Sessao,
    StatusSessao,
    Transcricao,
    TrechoTranscricao,
    Usuario,
)
from app.providers.base import EmbeddingProvider, TranscriptionProvider

log = get_logger(__name__)

#: Um bloco de 20 s em opus a 24 kbit/s tem ~60 KB. 1 MB dá folga para
#: navegador que grava com bitrate maior, e barra upload abusivo.
LIMITE_BYTES_BLOCO = 1_000_000
#: O último bloco chega depois do "encerrar": aceita por mais este tempo.
TOLERANCIA_APOS_ENCERRAR = timedelta(minutes=2)


class BlocoGrandeDemais(ErroDominio):
    codigo = "bloco_audio_grande"
    status_http = 413
    mensagem_padrao = "Bloco de áudio grande demais."


@dataclass(frozen=True, slots=True)
class Fala:
    falante: FalanteTranscricao
    inicio_ms: int
    fim_ms: int
    texto: str


class TranscricaoService:
    def __init__(
        self,
        sessao: AsyncSession,
        settings: Settings,
        transcricao: TranscriptionProvider,
        embeddings: EmbeddingProvider,
    ) -> None:
        self.db = sessao
        self.settings = settings
        self.transcricao = transcricao
        self.embeddings = embeddings

    # --- Autorização ---------------------------------------------------------

    def _falante(self, atendimento: Sessao, usuario: Usuario) -> FalanteTranscricao:
        """Só os dois da sessão. Qualquer outro recebe 404, como recurso alheio."""
        agendamento = atendimento.agendamento
        if usuario.id == agendamento.profissional_id:
            return FalanteTranscricao.PROFISSIONAL
        if usuario.id == agendamento.paciente_id:
            return FalanteTranscricao.PACIENTE
        raise NaoEncontrado("Sessão não encontrada.")

    def _aceita_bloco(self, atendimento: Sessao, agora: datetime) -> bool:
        if atendimento.status is StatusSessao.EM_ANDAMENTO:
            return True
        return (
            atendimento.status is StatusSessao.ENCERRADA
            and atendimento.encerrada_em is not None
            and agora - atendimento.encerrada_em <= TOLERANCIA_APOS_ENCERRAR
        )

    # --- Escrita -------------------------------------------------------------

    async def receber_bloco(self, atendimento: Sessao, usuario: Usuario, audio: bytes) -> int:
        """Transcreve, cifra e grava um bloco. Devolve quantas falas saíram."""
        falante = self._falante(atendimento, usuario)
        agora = agora_utc()
        if not self._aceita_bloco(atendimento, agora):
            metricas.TRANSCRICAO_BLOCOS.labels("fora_da_sessao").inc()
            raise SessaoNaoDisponivel("A sessão não está em andamento.")
        # Os dois aceites são condição de entrada; aqui é a defesa do pipeline.
        if not atendimento.transcricao_ativa:
            metricas.TRANSCRICAO_BLOCOS.labels("sem_consentimento").inc()
            raise ConsentimentoNecessario()
        if falante is FalanteTranscricao.PACIENTE and atendimento.paciente_admitido_em is None:
            raise SessaoNaoDisponivel("Aguarde o profissional admitir você na sala.")
        if len(audio) > LIMITE_BYTES_BLOCO:
            metricas.TRANSCRICAO_BLOCOS.labels("grande_demais").inc()
            raise BlocoGrandeDemais()
        if not audio:
            return 0

        provedor = self.transcricao.nome
        inicio = time.perf_counter()
        try:
            resultado = await self.transcricao.transcrever(audio, "pt")
        except Exception:
            metricas.TRANSCRICAO_BLOCOS.labels("erro").inc()
            log.exception("transcricao.falhou", sessao_id=str(atendimento.id))
            raise
        finally:
            # O áudio não sai desta função: sem referência, ele some aqui.
            del audio
        metricas.TRANSCRICAO_PROCESSAMENTO.labels(provedor).observe(time.perf_counter() - inicio)
        metricas.TRANSCRICAO_AUDIO_SEGUNDOS.labels(provedor).inc(resultado.duracao_ms / 1000)

        # Posição do bloco: termina agora, começou "duração" antes.
        base_sessao = atendimento.iniciada_em or agora
        fim_bloco_ms = max(0, int((agora - base_sessao).total_seconds() * 1000))
        inicio_bloco_ms = max(0, fim_bloco_ms - resultado.duracao_ms)

        transcricao = await self._transcricao_travada(atendimento)
        textos = [t.texto for t in resultado.trechos if t.texto.strip()]
        vetores = await self.embeddings.gerar(textos) if textos else []

        ultima = await self.db.scalar(
            select(func.coalesce(func.max(TrechoTranscricao.ordem), -1)).where(
                TrechoTranscricao.transcricao_id == transcricao.id
            )
        )
        proxima = int(ultima if ultima is not None else -1) + 1
        gravadas = 0
        for trecho, vetor in zip(
            (t for t in resultado.trechos if t.texto.strip()), vetores, strict=True
        ):
            ordem = proxima + gravadas
            self.db.add(
                TrechoTranscricao(
                    transcricao_id=transcricao.id,
                    ordem=ordem,
                    falante=falante,
                    inicio_ms=inicio_bloco_ms + trecho.inicio_ms,
                    fim_ms=inicio_bloco_ms + trecho.fim_ms,
                    texto_cifrado=cifrar_texto(
                        trecho.texto.strip(),
                        chave_base64=self.settings.chave_cripto_transcricao,
                        contexto=f"{transcricao.id}|{ordem}",
                    ),
                    embedding=list(vetor),
                    criado_em=agora,
                )
            )
            gravadas += 1

        transcricao.audio_processado_ms += resultado.duracao_ms
        transcricao.blocos += 1
        transcricao.ultimo_bloco_em = agora
        await self.db.flush()

        metricas.TRANSCRICAO_BLOCOS.labels("ok" if gravadas else "sem_fala").inc()
        if gravadas:
            metricas.TRANSCRICAO_TRECHOS.labels(falante.value).inc(gravadas)
        return gravadas

    async def _transcricao_travada(self, atendimento: Sessao) -> Transcricao:
        """A transcrição da sessão, criada se preciso, com a linha travada.

        A trava serializa os dois participantes gravando ao mesmo tempo: sem
        ela, os dois calculariam a mesma ``ordem`` e um falharia no UNIQUE.
        """
        await self.db.execute(
            insert(Transcricao)
            .values(
                sessao_id=atendimento.id,
                provedor=self.transcricao.nome,
                modelo=self.transcricao.modelo,
            )
            .on_conflict_do_nothing(index_elements=["sessao_id"])
        )
        transcricao = await self.db.scalar(
            select(Transcricao)
            .where(Transcricao.sessao_id == atendimento.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        assert transcricao is not None
        return transcricao

    # --- Leitura -------------------------------------------------------------

    async def ler(self, atendimento: Sessao, usuario: Usuario) -> list[Fala]:
        """A transcrição em ordem de tempo, decifrada. Só os dois da sessão.

        A equipe administrativa não lê (ADR 0003): nem passa por aqui.
        """
        self._falante(atendimento, usuario)
        transcricao_id = await self.db.scalar(
            select(Transcricao.id).where(Transcricao.sessao_id == atendimento.id)
        )
        if transcricao_id is None:
            return []
        trechos = (
            await self.db.execute(
                select(TrechoTranscricao)
                .where(TrechoTranscricao.transcricao_id == transcricao_id)
                .order_by(TrechoTranscricao.inicio_ms, TrechoTranscricao.ordem)
            )
        ).scalars()
        return [
            Fala(
                falante=t.falante,
                inicio_ms=t.inicio_ms,
                fim_ms=t.fim_ms,
                texto=decifrar_texto(
                    t.texto_cifrado,
                    chave_base64=self.settings.chave_cripto_transcricao,
                    contexto=t.contexto_aad(),
                ),
            )
            for t in trechos
        ]

    async def transcricao_de(self, sessao_id: uuid.UUID) -> Transcricao | None:
        resultado: Transcricao | None = await self.db.scalar(
            select(Transcricao).where(Transcricao.sessao_id == sessao_id)
        )
        return resultado
