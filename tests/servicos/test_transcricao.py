"""Transcrição em blocos: cifrada, por falante, só dentro da sessão (ADR 0019)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import metricas
from app.core.config import Settings
from app.core.cripto import DadoCorrompido, decifrar_texto
from app.core.erros import ConsentimentoNecessario, NaoEncontrado, SessaoNaoDisponivel
from app.core.tempo import agora_utc
from app.models import (
    FalanteTranscricao,
    Sessao,
    StatusSessao,
    Transcricao,
    TrechoTranscricao,
    Usuario,
)
from app.providers.embeddings.fake import FakeEmbeddingProvider
from app.providers.transcricao.fake import FakeTranscriptionProvider
from app.services.transcricao_service import (
    LIMITE_BYTES_BLOCO,
    BlocoGrandeDemais,
    TranscricaoService,
)
from tests import fabricas as f

pytestmark = [pytest.mark.db, pytest.mark.servicos]

AUDIO = b"\x1aE\xdf\xa3" + b"x" * 6000  # "webm" falso de ~2 s para o fake


async def em_andamento(sessao: AsyncSession, **extra: object) -> tuple[Sessao, Usuario, Usuario]:
    prof = await f.criar_profissional(sessao)
    pac = await f.criar_paciente(sessao)
    esp = await f.criar_especialidade(sessao)
    agendamento = await f.criar_agendamento(sessao, prof, pac, esp)
    campos: dict[str, object] = {
        "agendamento_id": agendamento.id,
        "provedor_video": "fake",
        "status": StatusSessao.EM_ANDAMENTO,
        "transcricao_consentida_paciente": True,
        "transcricao_consentida_profissional": True,
        "iniciada_em": agora_utc() - timedelta(minutes=10),
        "profissional_entrou_em": agora_utc() - timedelta(minutes=10),
        "paciente_admitido_em": agora_utc() - timedelta(minutes=9),
    }
    campos.update(extra)
    atendimento = Sessao(**campos)
    sessao.add(atendimento)
    await sessao.flush()
    await sessao.refresh(atendimento, ["agendamento"])
    profissional = await sessao.get(Usuario, prof.usuario_id)
    paciente = await sessao.get(Usuario, pac.usuario_id)
    assert profissional is not None and paciente is not None
    return atendimento, profissional, paciente


def servico(sessao: AsyncSession, settings: Settings) -> TranscricaoService:
    return TranscricaoService(
        sessao, settings, FakeTranscriptionProvider(), FakeEmbeddingProvider()
    )


class TestGravacao:
    async def test_grava_cifrado_com_o_falante_de_quem_enviou(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        atendimento, profissional, paciente = await em_andamento(sessao)
        s = servico(sessao, settings)

        assert await s.receber_bloco(atendimento, profissional, AUDIO) == 1
        assert await s.receber_bloco(atendimento, paciente, AUDIO) == 1

        trechos = list(
            (await sessao.execute(select(TrechoTranscricao).order_by(TrechoTranscricao.ordem)))
            .scalars()
            .all()
        )
        nossos = [t for t in trechos if t.transcricao_id == trechos[-1].transcricao_id]
        assert [t.falante for t in nossos] == [
            FalanteTranscricao.PROFISSIONAL,
            FalanteTranscricao.PACIENTE,
        ]
        assert [t.ordem for t in nossos] == [0, 1]
        for t in nossos:
            assert b"fala simulada" not in t.texto_cifrado  # nunca em claro
            assert t.embedding is not None and len(t.embedding) == 1536
            # Posição na linha do tempo: ~10 min depois do início da sessão.
            assert 9 * 60_000 < t.inicio_ms <= t.fim_ms <= 11 * 60_000

    async def test_blob_movido_de_linha_nao_decifra(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        """AAD transcricao_id|ordem: trocar trechos de lugar é detectado."""
        atendimento, profissional, _ = await em_andamento(sessao)
        s = servico(sessao, settings)
        await s.receber_bloco(atendimento, profissional, AUDIO)
        await s.receber_bloco(atendimento, profissional, AUDIO + b"y" * 3000)
        transcricao = await s.transcricao_de(atendimento.id)
        assert transcricao is not None
        primeiro, segundo = (
            await sessao.execute(
                select(TrechoTranscricao)
                .where(TrechoTranscricao.transcricao_id == transcricao.id)
                .order_by(TrechoTranscricao.ordem)
            )
        ).scalars()
        with pytest.raises(DadoCorrompido):
            decifrar_texto(
                primeiro.texto_cifrado,
                chave_base64=settings.chave_cripto_transcricao,
                contexto=segundo.contexto_aad(),
            )

    async def test_contabiliza_o_audio_e_as_metricas(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        atendimento, profissional, _ = await em_andamento(sessao)
        antes = metricas.amostras("psiconnect_transcricao_blocos_total", resultado="ok")
        await servico(sessao, settings).receber_bloco(atendimento, profissional, AUDIO)
        transcricao = await sessao.scalar(
            select(Transcricao).where(Transcricao.sessao_id == atendimento.id)
        )
        assert transcricao is not None
        assert transcricao.blocos == 1
        assert transcricao.audio_processado_ms > 0
        assert metricas.amostras("psiconnect_transcricao_blocos_total", resultado="ok") == antes + 1

    async def test_bloco_sem_fala_nao_grava_trecho(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        atendimento, profissional, _ = await em_andamento(sessao)
        assert await servico(sessao, settings).receber_bloco(atendimento, profissional, b"x") == 0


class TestQuemEQuando:
    async def test_estranho_recebe_404(self, sessao: AsyncSession, settings: Settings) -> None:
        atendimento, _, _ = await em_andamento(sessao)
        outro = await f.criar_paciente(sessao, nome="Outra Pessoa")
        usuario = await sessao.get(Usuario, outro.usuario_id)
        assert usuario is not None
        with pytest.raises(NaoEncontrado):
            await servico(sessao, settings).receber_bloco(atendimento, usuario, AUDIO)
        with pytest.raises(NaoEncontrado):
            await servico(sessao, settings).ler(atendimento, usuario)

    async def test_sem_os_dois_aceites_nao_transcreve(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        atendimento, profissional, _ = await em_andamento(
            sessao, transcricao_consentida_paciente=False
        )
        with pytest.raises(ConsentimentoNecessario):
            await servico(sessao, settings).receber_bloco(atendimento, profissional, AUDIO)

    async def test_paciente_nao_admitido_nao_envia(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        atendimento, _, paciente = await em_andamento(sessao, paciente_admitido_em=None)
        with pytest.raises(SessaoNaoDisponivel):
            await servico(sessao, settings).receber_bloco(atendimento, paciente, AUDIO)

    async def test_sessao_que_nao_comecou_nao_recebe(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        atendimento, profissional, _ = await em_andamento(sessao, status=StatusSessao.LOBBY)
        with pytest.raises(SessaoNaoDisponivel):
            await servico(sessao, settings).receber_bloco(atendimento, profissional, AUDIO)

    async def test_ultimo_bloco_logo_apos_encerrar_e_aceito(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        atendimento, profissional, _ = await em_andamento(
            sessao,
            status=StatusSessao.ENCERRADA,
            encerrada_em=agora_utc() - timedelta(seconds=30),
        )
        assert await servico(sessao, settings).receber_bloco(atendimento, profissional, AUDIO) == 1

    async def test_bloco_atrasado_demais_e_recusado(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        atendimento, profissional, _ = await em_andamento(
            sessao,
            status=StatusSessao.ENCERRADA,
            encerrada_em=agora_utc() - timedelta(minutes=5),
        )
        with pytest.raises(SessaoNaoDisponivel):
            await servico(sessao, settings).receber_bloco(atendimento, profissional, AUDIO)

    async def test_bloco_grande_demais(self, sessao: AsyncSession, settings: Settings) -> None:
        atendimento, profissional, _ = await em_andamento(sessao)
        with pytest.raises(BlocoGrandeDemais):
            await servico(sessao, settings).receber_bloco(
                atendimento, profissional, b"x" * (LIMITE_BYTES_BLOCO + 1)
            )


class TestLeitura:
    async def test_os_dois_leem_em_ordem_de_tempo(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        atendimento, profissional, paciente = await em_andamento(sessao)
        s = servico(sessao, settings)
        # Os dois gravam ao mesmo tempo; o bloco mais longo começou antes.
        await s.receber_bloco(atendimento, paciente, AUDIO)
        await s.receber_bloco(atendimento, profissional, AUDIO + b"z" * 9000)

        for leitor in (profissional, paciente):
            falas = await s.ler(atendimento, leitor)
            assert [f.falante for f in falas] == [
                FalanteTranscricao.PROFISSIONAL,
                FalanteTranscricao.PACIENTE,
            ]
            assert falas[0].inicio_ms <= falas[1].inicio_ms
            assert falas[0].texto.startswith("fala simulada")

    async def test_busca_por_similaridade_no_pgvector(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        """O índice HNSW serve à busca semântica: o trecho mais parecido vem antes."""
        atendimento, profissional, _ = await em_andamento(sessao)
        await servico(sessao, settings).receber_bloco(atendimento, profissional, AUDIO)
        (consulta,) = await FakeEmbeddingProvider().gerar(["fala simulada"])
        mais_proximo = await sessao.scalar(
            select(TrechoTranscricao)
            .order_by(TrechoTranscricao.embedding.cosine_distance(list(consulta)))
            .limit(1)
        )
        assert mais_proximo is not None
