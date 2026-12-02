"""/metrics: toda rota medida, por molde, e a rota fechada sem o token."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core import metricas
from app.core.config import Settings

pytestmark = [pytest.mark.web, pytest.mark.db]


def cliente(app: FastAPI) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="http://teste", follow_redirects=False
    )


class TestMedicao:
    async def test_rota_entra_pelo_molde_sem_o_id(self, app: FastAPI) -> None:
        """Um id por rótulo explodiria as séries e poria identificador no Prometheus."""
        molde = "/sessao/{agendamento_id}/estado"
        antes = metricas.amostras("psiconnect_http_requisicoes_total", rota=molde)
        async with cliente(app) as c:
            await c.get("/sessao/123e4567-e89b-12d3-a456-426614174000/estado")
        assert metricas.amostras("psiconnect_http_requisicoes_total", rota=molde) == antes + 1

    async def test_url_desconhecida_nao_cria_serie_nova(self, app: FastAPI) -> None:
        antes = metricas.amostras("psiconnect_http_requisicoes_total", rota="sem_rota")
        async with cliente(app) as c:
            await c.get("/qualquer-coisa-que-um-robo-tentou")
            await c.get("/outra-coisa")
        assert metricas.amostras("psiconnect_http_requisicoes_total", rota="sem_rota") == antes + 2

    async def test_latencia_e_status_por_rota(self, app: FastAPI) -> None:
        antes = metricas.amostras(
            "psiconnect_http_duracao_segundos_count", rota="/entrar", metodo="GET"
        )
        async with cliente(app) as c:
            await c.get("/entrar")
        assert (
            metricas.amostras(
                "psiconnect_http_duracao_segundos_count", rota="/entrar", metodo="GET"
            )
            == antes + 1
        )


def app_com_token(settings: Settings, token: str) -> FastAPI:
    """O token é lido das settings (congeladas) na montagem do app."""
    from app.main import create_app

    return create_app(settings.model_copy(update={"metricas_token": token}))


class TestRotaDeMetricas:
    async def test_sem_token_configurado_nao_existe(self, settings: Settings) -> None:
        async with cliente(app_com_token(settings, "")) as c:
            r = await c.get("/metrics", headers={"Authorization": "Bearer "})
        assert r.status_code == 404

    async def test_token_errado_nao_le(self, settings: Settings) -> None:
        async with cliente(app_com_token(settings, "certo")) as c:
            r = await c.get("/metrics", headers={"Authorization": "Bearer errado"})
        assert r.status_code == 404

    async def test_prometheus_le_com_o_token(self, app: FastAPI, settings: Settings) -> None:
        async with cliente(app) as c:
            await c.get("/entrar")
        async with cliente(app_com_token(settings, "certo")) as c:
            r = await c.get("/metrics", headers={"Authorization": "Bearer certo"})
        assert r.status_code == 200
        assert "psiconnect_http_requisicoes_total" in r.text
        assert 'rota="/entrar"' in r.text
