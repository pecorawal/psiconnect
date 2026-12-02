"""Uso do vídeo (V2): estimativa no encerramento, apuração pelo worker e relatório."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.tempo import agora_utc, para_local
from app.models import Sessao, StatusAgendamento, StatusSessao, Usuario
from app.providers.video.fake import FakeVideoProvider
from app.services.parametros_service import ParametrosService
from app.services.sessao_service import SessaoService
from app.services.uso_video_service import UsoVideoService
from app.workers import video
from tests import fabricas as f

pytestmark = [pytest.mark.db, pytest.mark.servicos]


async def sessao_em_andamento(
    sessao: AsyncSession, *, profissional_ha: int = 52, paciente_ha: int | None = 50
) -> Sessao:
    prof = await f.criar_profissional(sessao)
    pac = await f.criar_paciente(sessao)
    esp = await f.criar_especialidade(sessao)
    agendamento = await f.criar_agendamento(
        sessao,
        prof,
        pac,
        esp,
        inicio=agora_utc() - timedelta(minutes=55),
        status=StatusAgendamento.CONFIRMADO,
    )
    agora = agora_utc()
    atendimento = Sessao(
        agendamento_id=agendamento.id,
        provedor_video="fake",
        sala_nome=f"psi-{agendamento.id.hex[:8]}",
        status=StatusSessao.EM_ANDAMENTO,
        transcricao_consentida_paciente=True,
        transcricao_consentida_profissional=True,
        profissional_entrou_em=agora - timedelta(minutes=profissional_ha),
        paciente_entrou_em=agora - timedelta(minutes=profissional_ha),
        paciente_admitido_em=(
            agora - timedelta(minutes=paciente_ha) if paciente_ha is not None else None
        ),
        iniciada_em=agora - timedelta(minutes=profissional_ha),
    )
    sessao.add(atendimento)
    await sessao.flush()
    await sessao.refresh(atendimento, ["agendamento"])
    return atendimento


def servico(sessao: AsyncSession, settings: Settings) -> SessaoService:
    return SessaoService(sessao, ParametrosService(sessao, settings), FakeVideoProvider(settings))


class TestEstimativaNoEncerramento:
    async def test_cada_um_conta_da_propria_entrada(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        atendimento = await sessao_em_andamento(sessao)
        profissional = await sessao.get(Usuario, atendimento.agendamento.profissional_id)
        assert profissional is not None

        await servico(sessao, settings).encerrar(atendimento, profissional)

        # Arredonda para cima: 52 min e alguns milissegundos viram 53.
        assert atendimento.minutos_video_profissional in (52, 53)
        assert atendimento.minutos_video_paciente in (50, 51)
        assert atendimento.uso_video.participante_minutos in range(102, 105)
        assert atendimento.minutos_video_provedor is None

    async def test_paciente_conta_da_admissao_nao_do_lobby(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        """Na sala de espera ele ainda não está na chamada do provedor."""
        atendimento = await sessao_em_andamento(sessao, paciente_ha=None)
        profissional = await sessao.get(Usuario, atendimento.agendamento.profissional_id)
        assert profissional is not None

        await servico(sessao, settings).encerrar(atendimento, profissional)

        assert atendimento.minutos_video_paciente is None


class ProvedorComUso(FakeVideoProvider):
    def __init__(self, settings: Settings, minutos: int | None) -> None:
        super().__init__(settings)
        self.minutos = minutos
        self.consultas: list[str] = []

    async def participante_minutos(self, sala: str) -> int | None:
        self.consultas.append(sala)
        return self.minutos


class ProvedorFora(FakeVideoProvider):
    async def participante_minutos(self, sala: str) -> int | None:
        raise RuntimeError("provedor fora do ar")


async def encerrada_ha(sessao: AsyncSession, minutos: int) -> Sessao:
    atendimento = await sessao_em_andamento(sessao)
    atendimento.status = StatusSessao.ENCERRADA
    atendimento.encerrada_em = agora_utc() - timedelta(minutes=minutos)
    atendimento.minutos_video_profissional = 52
    atendimento.minutos_video_paciente = 50
    await sessao.flush()
    return atendimento


class TestApuracaoPeloWorker:
    async def test_grava_o_medido_pelo_provedor(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        atendimento = await encerrada_ha(sessao, 30)
        provedor = ProvedorComUso(settings, 97)

        assert await video.apurar_uso(sessao, provedor) >= 1
        assert atendimento.minutos_video_provedor == 97
        assert atendimento.uso_video_apurado_em is not None
        assert atendimento.uso_video.participante_minutos == 97

    async def test_espera_o_provedor_consolidar(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        atendimento = await encerrada_ha(sessao, 5)
        provedor = ProvedorComUso(settings, 97)

        await video.apurar_uso(sessao, provedor)
        assert atendimento.sala_nome not in provedor.consultas
        assert atendimento.uso_video_apurado_em is None

    async def test_sem_dado_do_provedor_fica_a_estimativa_e_nao_repergunta(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        atendimento = await encerrada_ha(sessao, 30)
        provedor = ProvedorComUso(settings, None)

        await video.apurar_uso(sessao, provedor)
        assert atendimento.uso_video_apurado_em is not None
        assert atendimento.uso_video.participante_minutos == 102

        await video.apurar_uso(sessao, provedor)
        assert provedor.consultas.count(atendimento.sala_nome or "") == 1

    async def test_falha_do_provedor_tenta_de_novo_depois(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        atendimento = await encerrada_ha(sessao, 30)

        await video.apurar_uso(sessao, ProvedorFora(settings))
        assert atendimento.uso_video_apurado_em is None


class TestRelatorio:
    async def test_soma_o_mes_com_a_melhor_fonte_de_cada_sessao(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        medida = await encerrada_ha(sessao, 1)
        medida.minutos_video_provedor = 97
        await encerrada_ha(sessao, 1)  # só estimativa: 52 + 50
        await sessao.flush()

        ParametrosService.invalidar_cache()
        hoje = para_local(agora_utc() - timedelta(minutes=1))
        relatorio = await UsoVideoService(sessao, ParametrosService(sessao, settings)).relatorio(
            hoje.year, hoje.month
        )

        ids = {linha.sessao_id for linha in relatorio.sessoes}
        assert medida.id in ids
        nossas = [linha for linha in relatorio.sessoes if linha.uso.minutos_profissional == 52]
        assert sorted(linha.uso.participante_minutos for linha in nossas)[:2] == [97, 102]
        assert relatorio.custo.participante_minutos >= 199
