"""Suíte de contrato do `IAProvider`: fake e DeepSeek (respx, sem rede)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import httpx
import pytest
import respx

from app.core.config import Settings
from app.core.erros import ProviderIndisponivel
from app.providers.base import IAProvider, MensagemIA
from app.providers.ia.deepseek import DeepSeekIAProvider, FalhaNaIA
from app.providers.ia.fake import FakeIAProvider
from app.providers.registry import _ia

pytestmark = pytest.mark.unit

BASE = "https://ia.teste"


def _settings(**extra: Any) -> Settings:
    campos: dict[str, Any] = {
        "ia_base_url": BASE,
        "ia_api_key": "chave-de-teste",  # notsecret
        "ia_modelo": "deepseek-flash",
        "chave_criptografia": "0" * 44,
        "secret_key": "x" * 40,
    }
    campos.update(extra)
    return Settings(**campos)


def _resposta_chat(**uso: int) -> dict[str, Any]:
    """`POST /chat/completions` no formato OpenAI, com os campos de cache do DeepSeek."""
    return {
        "id": "cmpl-1",
        "object": "chat.completion",
        "model": "deepseek-flash",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": "Olá!"}}],
        "usage": {
            "prompt_tokens": uso.get("entrada", 56),
            "completion_tokens": uso.get("saida", 17),
            "prompt_cache_hit_tokens": uso.get("cache", 0),
            "prompt_cache_miss_tokens": uso.get("entrada", 56) - uso.get("cache", 0),
        },
    }


MENSAGENS = [MensagemIA("system", "Seja breve."), MensagemIA("user", "Diga olá.")]


@pytest.fixture(params=["fake", "deepseek"])
def provedor(request: pytest.FixtureRequest) -> Any:
    with respx.mock as mock:
        mock.post(f"{BASE}/chat/completions").mock(
            return_value=httpx.Response(200, json=_resposta_chat())
        )
        if request.param == "fake":
            yield FakeIAProvider()
        else:
            yield DeepSeekIAProvider(_settings())


class TestContratoComum:
    async def test_resposta_traz_texto_e_tokens(self, provedor: IAProvider) -> None:
        resposta = await provedor.completar(MENSAGENS, max_tokens=60)
        assert resposta.texto
        assert resposta.modelo
        assert resposta.tokens_entrada > 0
        assert resposta.tokens_saida > 0
        assert 0 <= resposta.tokens_entrada_cache <= resposta.tokens_entrada


class TestDeepSeek:
    async def test_envia_o_formato_openai(self) -> None:
        with respx.mock as mock:
            rota = mock.post(f"{BASE}/chat/completions").mock(
                return_value=httpx.Response(200, json=_resposta_chat())
            )
            await DeepSeekIAProvider(_settings()).completar(MENSAGENS, max_tokens=60)
        pedido = rota.calls.last.request
        assert pedido.headers["authorization"] == "Bearer chave-de-teste"
        import json

        corpo = json.loads(pedido.content)
        assert corpo["model"] == "deepseek-flash"
        assert corpo["max_tokens"] == 60
        assert corpo["messages"][1] == {"role": "user", "content": "Diga olá."}

    async def test_le_o_cache_do_provedor(self) -> None:
        with respx.mock as mock:
            mock.post(f"{BASE}/chat/completions").mock(
                return_value=httpx.Response(200, json=_resposta_chat(entrada=100, cache=80))
            )
            resposta = await DeepSeekIAProvider(_settings()).completar(MENSAGENS)
        assert resposta.tokens_entrada == 100
        assert resposta.tokens_entrada_cache == 80

    async def test_saldo_em_dolar(self) -> None:
        with respx.mock as mock:
            mock.get(f"{BASE}/user/balance").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "is_available": True,
                        "balance_infos": [
                            {"currency": "CNY", "total_balance": "10.00"},
                            {"currency": "USD", "total_balance": "13.47"},
                        ],
                    },
                )
            )
            assert await DeepSeekIAProvider(_settings()).saldo_usd() == Decimal("13.47")

    async def test_erro_do_provedor_vira_erro_de_dominio(self) -> None:
        with respx.mock as mock:
            mock.post(f"{BASE}/chat/completions").mock(
                return_value=httpx.Response(
                    402, json={"error": {"message": "Insufficient Balance", "type": "pagamento"}}
                )
            )
            with pytest.raises(FalhaNaIA):
                await DeepSeekIAProvider(_settings()).completar(MENSAGENS)

    async def test_resposta_sem_escolhas_nao_passa(self) -> None:
        with respx.mock as mock:
            mock.post(f"{BASE}/chat/completions").mock(
                return_value=httpx.Response(200, json={"choices": [], "usage": {}})
            )
            with pytest.raises(FalhaNaIA):
                await DeepSeekIAProvider(_settings()).completar(MENSAGENS)


class TestRegistro:
    def test_sem_chave_falha_no_boot(self) -> None:
        with pytest.raises(ProviderIndisponivel):
            _ia(_settings(ia_provider="deepseek", ia_api_key=""))

    def test_credito_de_teste_nao_roda_em_producao(self) -> None:
        """Dado real de paciente não vai para o DeepSeek antes do parecer (S6)."""
        with pytest.raises(ProviderIndisponivel):
            _ia(_settings(ia_provider="deepseek", app_env="producao"))
