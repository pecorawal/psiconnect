"""Avaliação pendente: some ao ser avaliada, não reabre e devolve à marcação."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.tempo import agora_utc
from app.models import Agendamento, PerfilPaciente, PerfilProfissional, StatusAgendamento
from tests import fabricas as f
from tests.web.test_profissional import logar

pytestmark = [pytest.mark.web, pytest.mark.db]

NOTAS = {"nota_plataforma": "5", "nota_profissional": "4", "nota_proprio_cuidado": "3"}


def cliente(app: FastAPI) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="http://teste", follow_redirects=False
    )


async def duas_realizadas(
    sessao: AsyncSession,
) -> tuple[PerfilProfissional, PerfilPaciente, Agendamento, Agendamento]:
    prof = await f.criar_profissional(sessao)
    pac = await f.criar_paciente(sessao)
    esp = await f.criar_especialidade(sessao)
    antiga = await f.criar_agendamento(
        sessao,
        prof,
        pac,
        esp,
        inicio=agora_utc() - timedelta(days=4),
        status=StatusAgendamento.REALIZADO,
    )
    recente = await f.criar_agendamento(
        sessao,
        prof,
        pac,
        esp,
        inicio=agora_utc() - timedelta(days=1),
        status=StatusAgendamento.REALIZADO,
    )
    return prof, pac, antiga, recente


async def avaliar(
    c: AsyncClient, headers: dict[str, str], agendamento_id: object, voltar: str = ""
) -> str:
    r = await c.post(
        f"/avaliacao/{agendamento_id}", data={**NOTAS, "voltar": voltar}, headers=headers
    )
    assert r.status_code == 303, r.text
    return r.headers["location"]


class TestPainel:
    async def test_avaliada_some_da_lista_de_pendentes(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        _, pac, antiga, recente = await duas_realizadas(sessao)
        async with cliente(app) as c:
            headers = await logar(c, app, sessao, settings, pac.usuario_id)
            painel = (await c.get("/painel")).text
            assert "2 avaliações pendentes" in painel

            await avaliar(c, headers, antiga.id)
            painel = (await c.get("/painel")).text
            assert "Avaliação pendente" in painel
            assert f'href="/avaliacao/{antiga.id}"' not in painel
            assert f'href="/avaliacao/{recente.id}"' in painel

            await avaliar(c, headers, recente.id)
            painel = (await c.get("/painel?avaliada=1")).text
        assert "avaliações pendentes" not in painel
        assert "Avaliação pendente" not in painel
        assert "/avaliacao/" not in painel
        assert "Obrigado! Sua avaliação foi registrada." in painel


class TestEncadeamento:
    async def test_depois_de_avaliar_abre_a_proxima(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        _, pac, antiga, recente = await duas_realizadas(sessao)
        async with cliente(app) as c:
            headers = await logar(c, app, sessao, settings, pac.usuario_id)
            destino = await avaliar(c, headers, antiga.id)
            assert destino.startswith(f"/avaliacao/{recente.id}")
            assert await avaliar(c, headers, recente.id) == "/painel?avaliada=1"

    async def test_ja_avaliada_nao_reabre(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        _, pac, antiga, recente = await duas_realizadas(sessao)
        async with cliente(app) as c:
            headers = await logar(c, app, sessao, settings, pac.usuario_id)
            await avaliar(c, headers, antiga.id)
            r = await c.get(f"/avaliacao/{antiga.id}")
        assert r.status_code == 303
        assert r.headers["location"].startswith(f"/avaliacao/{recente.id}")


class TestAntesDeMarcar:
    async def test_marcar_com_pendencia_leva_a_avaliacao_e_volta(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        prof, pac, antiga, recente = await duas_realizadas(sessao)
        marcar = f"/paciente/agendar/{prof.usuario_id}"
        async with cliente(app) as c:
            headers = await logar(c, app, sessao, settings, pac.usuario_id)
            r = await c.post(
                marcar,
                data={"inicio": agora_utc().isoformat(), "especialidade_id": "x"},
                headers=headers,
            )
            assert r.status_code == 303
            assert r.headers["location"].startswith(f"/avaliacao/{antiga.id}?antes_de_marcar=1")

            formulario = (await c.get(r.headers["location"])).text
            assert "Faltam 2 avaliações" in formulario
            assert f'name="voltar" value="{marcar}"' in formulario

            seguinte = await avaliar(c, headers, antiga.id, voltar=marcar)
            assert seguinte.startswith(f"/avaliacao/{recente.id}")
            assert await avaliar(c, headers, recente.id, voltar=marcar) == marcar

    async def test_voltar_para_fora_do_site_e_ignorado(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        _, pac, antiga, recente = await duas_realizadas(sessao)
        async with cliente(app) as c:
            headers = await logar(c, app, sessao, settings, pac.usuario_id)
            await avaliar(c, headers, antiga.id)
            destino = await avaliar(c, headers, recente.id, voltar="https://site-falso.test")
        assert destino == "/painel?avaliada=1"
