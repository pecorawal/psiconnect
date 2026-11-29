"""Cancelamento pela interface: paciente cancela e reagenda, profissional trava."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.tempo import agora_utc
from app.models import StatusAgendamento
from app.services.credito_service import CreditoService
from tests import fabricas as f
from tests.servicos.test_credito_service import _comprar_pacote
from tests.web.test_profissional import cliente, logar

pytestmark = [pytest.mark.web, pytest.mark.db]


async def confirmada(sessao: AsyncSession, *, faltam: timedelta):  # type: ignore[no-untyped-def]
    prof = await f.criar_profissional(sessao)
    pac = await f.criar_paciente(sessao, nome="Marina Costa")
    esp = await f.criar_especialidade(sessao)
    await f.adicionar_especialidade(sessao, prof, esp, ordem=1)
    await _comprar_pacote(sessao, pac, prof, esp)
    agendamento = await f.criar_agendamento(
        sessao, prof, pac, esp, inicio=agora_utc() + faltam, status=StatusAgendamento.CONFIRMADO
    )
    await CreditoService(sessao).consumir(agendamento)
    return prof, pac, agendamento


class TestPaciente:
    async def test_painel_oferece_cancelar(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        _, pac, agendamento = await confirmada(sessao, faltam=timedelta(days=2))
        async with cliente(app) as c:
            await logar(c, app, sessao, settings, pac.usuario_id)
            pagina = (await c.get("/painel")).text
        assert f"/paciente/agendamentos/{agendamento.id}/cancelar" in pagina

    async def test_cancelar_a_tempo_pergunta_se_quer_reagendar(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        prof, pac, agendamento = await confirmada(sessao, faltam=timedelta(days=2))
        url = f"/paciente/agendamentos/{agendamento.id}"

        async with cliente(app) as c:
            headers = await logar(c, app, sessao, settings, pac.usuario_id)
            assert "volta para o seu saldo" in (await c.get(f"{url}/cancelar")).text

            r = await c.post(f"{url}/cancelar", headers=headers)
            assert r.status_code == 303
            assert r.headers["location"] == f"{url}/cancelado"

            pagina = (await c.get(f"{url}/cancelado")).text
            assert "Deseja reagendar agora?" in pagina
            assert "5 sessões" in pagina
            link = f"/paciente/agendar/{prof.usuario_id}?reagendar={agendamento.id}"
            assert link in pagina

            horarios = await c.get(link)
            assert horarios.status_code == 200
            assert "Reagendando a sessão" in horarios.text

        await sessao.refresh(agendamento)
        assert agendamento.status is StatusAgendamento.CANCELADO_PACIENTE

    async def test_cancelar_em_cima_da_hora_avisa_que_consome(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        _, pac, agendamento = await confirmada(sessao, faltam=timedelta(minutes=60))
        url = f"/paciente/agendamentos/{agendamento.id}"
        async with cliente(app) as c:
            headers = await logar(c, app, sessao, settings, pac.usuario_id)
            assert "consome a sessão" in (await c.get(f"{url}/cancelar")).text
            await c.post(f"{url}/cancelar", headers=headers)
            pagina = (await c.get(f"{url}/cancelado")).text
        assert "a sessão foi consumida" in pagina
        assert "Deseja reagendar agora?" not in pagina

    async def test_sessao_de_outro_paciente_e_404(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        _, _, agendamento = await confirmada(sessao, faltam=timedelta(days=2))
        intruso = await f.criar_paciente(sessao)
        url = f"/paciente/agendamentos/{agendamento.id}"
        async with cliente(app) as c:
            headers = await logar(c, app, sessao, settings, intruso.usuario_id)
            assert (await c.get(f"{url}/cancelar")).status_code == 404
            assert (await c.post(f"{url}/cancelar", headers=headers)).status_code == 404
            assert (await c.get(f"{url}/cancelado")).status_code == 404
        assert agendamento.status is StatusAgendamento.CONFIRMADO


class TestProfissional:
    async def test_ve_o_cancelamento_e_trava_o_horario(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        prof, pac, agendamento = await confirmada(sessao, faltam=timedelta(days=2))

        async with cliente(app) as c:
            headers = await logar(c, app, sessao, settings, pac.usuario_id)
            await c.post(f"/paciente/agendamentos/{agendamento.id}/cancelar", headers=headers)

        async with cliente(app) as c:
            headers = await logar(c, app, sessao, settings, prof.usuario_id)
            pagina = (await c.get("/painel")).text
            assert "Marina cancelou a tempo" in pagina
            assert "Horário livre para outro paciente" in pagina
            assert "Travar este horário" in pagina

            r = await c.post(
                f"/profissional/cancelamentos/{agendamento.id}/travar", headers=headers
            )
            assert r.status_code == 303
            pagina = (await c.get("/painel")).text
            assert "Horário travado" in pagina
            assert "Liberar o horário" in pagina

    async def test_outro_profissional_nao_trava(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        _, pac, agendamento = await confirmada(sessao, faltam=timedelta(days=2))
        async with cliente(app) as c:
            headers = await logar(c, app, sessao, settings, pac.usuario_id)
            await c.post(f"/paciente/agendamentos/{agendamento.id}/cancelar", headers=headers)

        intruso = await f.criar_profissional(sessao)
        async with cliente(app) as c:
            headers = await logar(c, app, sessao, settings, intruso.usuario_id)
            r = await c.post(
                f"/profissional/cancelamentos/{agendamento.id}/travar", headers=headers
            )
        assert r.status_code == 404
