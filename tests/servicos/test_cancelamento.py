"""Política de cancelamento e trava de horário (ADR 0014)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.erros import CancelamentoNaoPermitido, NaoEncontrado, SlotIndisponivel
from app.core.tempo import agora_utc
from app.models import (
    BloqueioAgenda,
    CreditoSessao,
    Notificacao,
    Sessao,
    StatusAgendamento,
    StatusCredito,
    StatusSessao,
)
from app.services.agendamento_service import AgendamentoService, PedidoReserva
from app.services.cancelamento_service import CancelamentoService, HorarioJaReservado
from app.services.credito_service import CreditoService
from app.services.parametros_service import ParametrosService
from app.workers import agenda as tarefas
from tests import fabricas as f
from tests.servicos.test_credito_service import _comprar_pacote

pytestmark = [pytest.mark.db, pytest.mark.servicos]


def servico(sessao: AsyncSession, settings: Settings) -> AgendamentoService:
    ParametrosService.invalidar_cache()
    return AgendamentoService(sessao, ParametrosService(sessao, settings))


async def confirmada(sessao: AsyncSession, *, faltam: timedelta):  # type: ignore[no-untyped-def]
    """Sessão confirmada, paga com crédito de um pacote de 5."""
    prof = await f.criar_profissional(sessao)
    pac = await f.criar_paciente(sessao)
    esp = await f.criar_especialidade(sessao)
    await f.adicionar_especialidade(sessao, prof, esp, ordem=1)
    await _comprar_pacote(sessao, pac, prof, esp)
    agendamento = await f.criar_agendamento(
        sessao, prof, pac, esp, inicio=agora_utc() + faltam, status=StatusAgendamento.CONFIRMADO
    )
    await CreditoService(sessao).consumir(agendamento)
    return prof, pac, esp, agendamento


async def saldo(sessao: AsyncSession, paciente_id) -> int:  # type: ignore[no-untyped-def]
    return sum(s.disponiveis for s in await CreditoService(sessao).saldo(paciente_id))


class TestPolitica:
    async def test_paciente_a_tempo_recebe_a_sessao_de_volta(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        prof, pac, _, agendamento = await confirmada(sessao, faltam=timedelta(days=2))
        assert await saldo(sessao, pac.usuario_id) == 4

        resultado = await servico(sessao, settings).cancelar(
            agendamento.id, por_id=pac.usuario_id, pelo_paciente=True
        )

        assert resultado.credito_devolvido
        assert agendamento.status is StatusAgendamento.CANCELADO_PACIENTE
        assert await saldo(sessao, pac.usuario_id) == 5

        templates = {
            (n.template, n.usuario_id)
            for n in (
                await sessao.scalars(
                    select(Notificacao).where(
                        Notificacao.contexto["agendamento_id"].astext == str(agendamento.id)
                    )
                )
            ).all()
        }
        assert ("cancelamento_paciente", pac.usuario_id) in templates
        assert ("cancelamento_profissional", prof.usuario_id) in templates

    async def test_paciente_com_menos_de_2h_perde_a_sessao(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        _, pac, _, agendamento = await confirmada(sessao, faltam=timedelta(minutes=90))

        resultado = await servico(sessao, settings).cancelar(
            agendamento.id, por_id=pac.usuario_id, pelo_paciente=True
        )

        assert not resultado.credito_devolvido
        assert await saldo(sessao, pac.usuario_id) == 4
        credito = await sessao.scalar(
            select(CreditoSessao).where(CreditoSessao.agendamento_id == agendamento.id)
        )
        assert credito is not None
        assert credito.status is StatusCredito.CONSUMIDO

    async def test_profissional_cancelando_sempre_devolve(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        prof, pac, _, agendamento = await confirmada(sessao, faltam=timedelta(minutes=30))

        resultado = await servico(sessao, settings).cancelar(
            agendamento.id, por_id=prof.usuario_id, pelo_paciente=False
        )

        assert resultado.credito_devolvido
        assert agendamento.status is StatusAgendamento.CANCELADO_PROFISSIONAL
        assert await saldo(sessao, pac.usuario_id) == 5

    async def test_nao_cancela_duas_vezes(self, sessao: AsyncSession, settings: Settings) -> None:
        _, pac, _, agendamento = await confirmada(sessao, faltam=timedelta(days=2))
        s = servico(sessao, settings)
        await s.cancelar(agendamento.id, por_id=pac.usuario_id, pelo_paciente=True)
        with pytest.raises(CancelamentoNaoPermitido):
            await s.cancelar(agendamento.id, por_id=pac.usuario_id, pelo_paciente=True)
        # E não devolveu um crédito a mais.
        assert await saldo(sessao, pac.usuario_id) == 5

    async def test_nao_cancela_sessao_que_ja_comecou(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        _, pac, _, agendamento = await confirmada(sessao, faltam=timedelta(minutes=-5))
        with pytest.raises(CancelamentoNaoPermitido):
            await servico(sessao, settings).cancelar(
                agendamento.id, por_id=pac.usuario_id, pelo_paciente=True
            )

    async def test_sala_preparada_e_fechada(self, sessao: AsyncSession, settings: Settings) -> None:
        _, pac, _, agendamento = await confirmada(sessao, faltam=timedelta(minutes=15))
        sala = Sessao(
            agendamento_id=agendamento.id, provedor_video="fake", status=StatusSessao.SALA_PRONTA
        )
        sessao.add(sala)
        await sessao.flush()

        await servico(sessao, settings).cancelar(
            agendamento.id, por_id=pac.usuario_id, pelo_paciente=True
        )
        assert sala.status is StatusSessao.CANCELADA

    async def test_falta_do_profissional_devolve_a_sessao(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        _, pac, _, agendamento = await confirmada(sessao, faltam=timedelta(minutes=-30))
        sessao.add(
            Sessao(
                agendamento_id=agendamento.id,
                provedor_video="fake",
                status=StatusSessao.LOBBY,
                paciente_entrou_em=agendamento.inicio_utc,
            )
        )
        await sessao.flush()
        ParametrosService.invalidar_cache()

        await tarefas.marcar_no_show(sessao, ParametrosService(sessao, settings))

        assert agendamento.status is StatusAgendamento.NO_SHOW_PROFISSIONAL
        assert await saldo(sessao, pac.usuario_id) == 5

    async def test_falta_do_paciente_consome_a_sessao(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        _, pac, _, agendamento = await confirmada(sessao, faltam=timedelta(minutes=-30))
        sessao.add(
            Sessao(
                agendamento_id=agendamento.id,
                provedor_video="fake",
                status=StatusSessao.SALA_PRONTA,
            )
        )
        await sessao.flush()
        ParametrosService.invalidar_cache()

        await tarefas.marcar_no_show(sessao, ParametrosService(sessao, settings))

        assert agendamento.status is StatusAgendamento.NO_SHOW_PACIENTE
        assert await saldo(sessao, pac.usuario_id) == 4


class TestAgendaDoProfissional:
    async def _cancelada(self, sessao: AsyncSession, settings: Settings):  # type: ignore[no-untyped-def]
        prof, pac, esp, agendamento = await confirmada(sessao, faltam=timedelta(days=3))
        await servico(sessao, settings).cancelar(
            agendamento.id, por_id=pac.usuario_id, pelo_paciente=True
        )
        return prof, esp, agendamento

    async def _reservar_outro(self, sessao, settings, prof, esp, agendamento):  # type: ignore[no-untyped-def]
        outro = await f.criar_paciente(sessao)
        return await servico(sessao, settings).reservar(
            PedidoReserva(
                paciente=outro,
                profissional=prof,
                especialidade_id=esp.id,
                inicio_utc=agendamento.inicio_utc,
            )
        )

    async def test_horario_volta_livre_para_outro_paciente(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        prof, esp, agendamento = await self._cancelada(sessao, settings)

        [aviso] = await CancelamentoService(sessao).do_profissional(prof.usuario_id)
        assert aviso.a_tempo and not aviso.travado and not aviso.reocupado

        novo = await self._reservar_outro(sessao, settings, prof, esp, agendamento)
        assert novo.status is StatusAgendamento.PENDENTE_PAGAMENTO

        [aviso] = await CancelamentoService(sessao).do_profissional(prof.usuario_id)
        assert aviso.reocupado
        with pytest.raises(HorarioJaReservado):
            await CancelamentoService(sessao).travar(prof.usuario_id, agendamento.id)

    async def test_horario_travado_recusa_nova_reserva(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        prof, esp, agendamento = await self._cancelada(sessao, settings)
        cancelamentos = CancelamentoService(sessao)

        await cancelamentos.travar(prof.usuario_id, agendamento.id)
        await cancelamentos.travar(prof.usuario_id, agendamento.id)  # idempotente
        travas = (
            await sessao.scalars(
                select(BloqueioAgenda).where(BloqueioAgenda.profissional_id == prof.usuario_id)
            )
        ).all()
        assert len(travas) == 1
        [aviso] = await cancelamentos.do_profissional(prof.usuario_id)
        assert aviso.travado

        with pytest.raises(SlotIndisponivel):
            await self._reservar_outro(sessao, settings, prof, esp, agendamento)

    async def test_liberar_desfaz_a_trava(self, sessao: AsyncSession, settings: Settings) -> None:
        prof, esp, agendamento = await self._cancelada(sessao, settings)
        cancelamentos = CancelamentoService(sessao)
        await cancelamentos.travar(prof.usuario_id, agendamento.id)
        await cancelamentos.liberar(prof.usuario_id, agendamento.id)

        novo = await self._reservar_outro(sessao, settings, prof, esp, agendamento)
        assert novo.id

    async def test_liberar_nao_apaga_ferias(self, sessao: AsyncSession, settings: Settings) -> None:
        prof, _, agendamento = await self._cancelada(sessao, settings)
        ferias = BloqueioAgenda(
            profissional_id=prof.usuario_id,
            inicio_utc=agendamento.inicio_utc - timedelta(days=1),
            fim_utc=agendamento.inicio_utc + timedelta(days=1),
            motivo="Férias",
        )
        sessao.add(ferias)
        await sessao.flush()

        await CancelamentoService(sessao).liberar(prof.usuario_id, agendamento.id)
        assert await sessao.get(BloqueioAgenda, ferias.id) is not None

    async def test_outro_profissional_nao_trava(
        self, sessao: AsyncSession, settings: Settings
    ) -> None:
        _, _, agendamento = await self._cancelada(sessao, settings)
        intruso = await f.criar_profissional(sessao)
        with pytest.raises(NaoEncontrado):
            await CancelamentoService(sessao).travar(intruso.usuario_id, agendamento.id)
