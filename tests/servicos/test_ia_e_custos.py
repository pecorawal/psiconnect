"""IA contabilizada por sessão, orçamento mensal e o relatório de custos."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import metricas
from app.core.config import Settings
from app.core.tempo import agora_utc, para_local
from app.models import ChaveParametro, ParametroSistema, Sessao, StatusSessao, UsoIA
from app.providers.armazenamento.local import LocalStorageProvider
from app.providers.base import MensagemIA, RespostaIA
from app.providers.ia.fake import FakeIAProvider
from app.services.custos_service import CustosService
from app.services.ia_service import IAService, OrcamentoIAEsgotado
from app.services.parametros_service import ParametrosService
from app.workers import metricas as metricas_worker
from tests import fabricas as f

pytestmark = [pytest.mark.db, pytest.mark.servicos]

PERGUNTA = [MensagemIA("user", "uma pergunta sintética de teste")]


def parametros(sessao: AsyncSession, settings: Settings) -> ParametrosService:
    ParametrosService.invalidar_cache()
    return ParametrosService(sessao, settings)


async def definir(sessao: AsyncSession, chave: str, valor: object) -> None:
    parametro = await sessao.get(ParametroSistema, chave)
    if parametro is None:
        sessao.add(ParametroSistema(chave=chave, valor=valor, tipo="decimal", descricao="teste"))
    else:
        parametro.valor = valor
    await sessao.flush()
    ParametrosService.invalidar_cache()


async def uma_sessao(sessao: AsyncSession) -> Sessao:
    prof = await f.criar_profissional(sessao)
    pac = await f.criar_paciente(sessao)
    esp = await f.criar_especialidade(sessao)
    agendamento = await f.criar_agendamento(sessao, prof, pac, esp)
    atendimento = Sessao(
        agendamento_id=agendamento.id, provedor_video="fake", status=StatusSessao.ENCERRADA
    )
    sessao.add(atendimento)
    await sessao.flush()
    return atendimento


class IAQueCobra(FakeIAProvider):
    """Tokens fixos, para o custo dar um número conhecido."""

    async def completar(
        self, mensagens: Sequence[MensagemIA], *, modelo: str | None = None, max_tokens: int = 512
    ) -> RespostaIA:
        return RespostaIA("ok", "modelo-teste", 1_000_000, 0, 1_000_000)


class IAForaDoAr(FakeIAProvider):
    async def completar(
        self, mensagens: Sequence[MensagemIA], *, modelo: str | None = None, max_tokens: int = 512
    ) -> RespostaIA:
        raise RuntimeError("fora do ar")


class TestIAService:
    async def test_registra_tokens_e_custo_da_sessao(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        await definir(sessao, ChaveParametro.IA_ORCAMENTO_MENSAL_USD, 1000)
        atendimento = await uma_sessao(sessao)
        antes = metricas.amostras(
            "psiconnect_ia_tokens_total", modelo="modelo-teste", finalidade="resumo_teste"
        )

        servico = IAService(sessao, parametros(sessao, settings), IAQueCobra())
        await servico.completar(PERGUNTA, finalidade="resumo_teste", sessao_id=atendimento.id)

        uso = await sessao.scalar(select(UsoIA).where(UsoIA.sessao_id == atendimento.id))
        assert uso is not None
        assert uso.sucesso
        assert uso.tokens_entrada == uso.tokens_saida == 1_000_000
        assert uso.custo_usd > 0
        depois = metricas.amostras(
            "psiconnect_ia_tokens_total", modelo="modelo-teste", finalidade="resumo_teste"
        )
        assert depois - antes == 2_000_000

    async def test_nao_guarda_o_conteudo(self) -> None:
        """Só números: prompt e resposta não têm coluna."""
        colunas = set(UsoIA.__table__.columns.keys())
        assert not colunas & {"prompt", "resposta", "texto", "conteudo", "mensagens"}

    async def test_orcamento_esgotado_recusa_sem_chamar(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        await definir(sessao, ChaveParametro.IA_ORCAMENTO_MENSAL_USD, 0)
        ia = FakeIAProvider()
        with pytest.raises(OrcamentoIAEsgotado):
            await IAService(sessao, parametros(sessao, settings), ia).completar(
                PERGUNTA, finalidade="teste"
            )
        assert ia.chamadas == []

    async def test_falha_tambem_fica_registrada(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        await definir(sessao, ChaveParametro.IA_ORCAMENTO_MENSAL_USD, 1000)
        atendimento = await uma_sessao(sessao)
        with pytest.raises(RuntimeError):
            await IAService(sessao, parametros(sessao, settings), IAForaDoAr()).completar(
                PERGUNTA, finalidade="teste", sessao_id=atendimento.id
            )
        uso = await sessao.scalar(select(UsoIA).where(UsoIA.sessao_id == atendimento.id))
        assert uso is not None
        assert not uso.sucesso
        assert uso.custo_usd == Decimal(0)


class TestRelatorioDeCustos:
    async def test_junta_ia_banco_e_arquivos(
        self, sessao: AsyncSession, settings: Settings, tmp_path: Path
    ) -> None:
        await definir(sessao, ChaveParametro.IA_ORCAMENTO_MENSAL_USD, 1000)
        atendimento = await uma_sessao(sessao)
        p = parametros(sessao, settings)
        await IAService(sessao, p, IAQueCobra()).completar(
            PERGUNTA, finalidade="teste", sessao_id=atendimento.id
        )
        armazenamento = LocalStorageProvider(
            settings.model_copy(update={"armazenamento_local_dir": tmp_path})
        )
        await armazenamento.salvar("fotos/a.jpg", b"x" * 2048, "image/jpeg")
        await armazenamento.salvar("documentos/b.bin", b"y" * 1024, "application/octet-stream")

        hoje = para_local(agora_utc())
        relatorio = await CustosService(sessao, p, FakeIAProvider(), armazenamento).relatorio(
            hoje.year, hoje.month
        )

        assert relatorio.ia.chamadas >= 1
        assert any(s.sessao_id == atendimento.id for s in relatorio.ia.por_sessao)
        assert relatorio.custo_usd["ia"] > 0
        assert relatorio.banco_bytes > 0
        assert relatorio.objetos is not None
        assert relatorio.objetos.bytes_por_tipo == {"fotos": 2048, "documentos": 1024}
        assert set(relatorio.custo_usd) == {"infra", "ia", "video", "banco", "arquivos"}
        assert relatorio.total_usd == sum(relatorio.custo_usd.values())

        metricas_worker.publicar_custos(relatorio)
        assert metricas_worker.ARQUIVOS_TOTAL._value.get() == 2
        assert metricas_worker.BANCO_BYTES._value.get() == relatorio.banco_bytes
