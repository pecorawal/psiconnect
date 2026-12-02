"""DeepSeek — API compatível com OpenAI (``/chat/completions``).

Usado na fase de testes com os créditos do dono do projeto, que são poucos:
por isso todo uso passa pelo ``IAService`` (registro por sessão e orçamento
mensal) e o saldo da conta é lido de ``/user/balance`` para conferir a
estimativa com o que o provedor de fato descontou.

**Só dado sintético** até o parecer jurídico (S6): o DeepSeek processa fora do
Brasil, e transcrição de sessão é dado sensível de saúde.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.core.config import Settings
from app.core.erros import ErroDominio
from app.core.logging import get_logger
from app.providers.base import MensagemIA, RespostaIA
from app.services.regras.custo_ia import PrecoModelo

log = get_logger(__name__)

TIMEOUT = httpx.Timeout(120.0, connect=10.0)
MODELO_PADRAO = "deepseek-flash"

#: Tabela oficial (api-docs.deepseek.com/quick_start/pricing, consultada em
#: 2026-12-02), preço de **pico** em dólar por milhão de tokens. Fora do pico
#: é a metade. Mudou a tabela, muda aqui (e o teste que a fixa).
PRECOS_PICO: dict[str, PrecoModelo] = {
    "deepseek-flash": PrecoModelo(Decimal("0.3"), Decimal("0.006"), Decimal("1.2")),
    "deepseek-v4-pro": PrecoModelo(Decimal("1.32"), Decimal("0.044"), Decimal("3.96")),
}
#: Nomes antigos ainda aceitos e cobrados pelo preço do Flash.
APELIDOS = {
    "deepseek-v4-flash": "deepseek-flash",
    "deepseek-v4-flash-vision-exp": "deepseek-flash",
}
#: Pico: 01h–04h e 06h–10h UTC, de segunda a sexta. Os feriados chineses
#: (fora do pico) não entram: nesses dias a estimativa sai maior que o real,
#: o lado seguro para um orçamento curto.
HORAS_PICO_UTC = frozenset({1, 2, 3, 6, 7, 8, 9})


def eh_pico(quando: datetime) -> bool:
    utc = quando.astimezone(UTC)
    return utc.weekday() < 5 and utc.hour in HORAS_PICO_UTC


class FalhaNaIA(ErroDominio):
    codigo = "falha_ia"
    status_http = 502
    mensagem_padrao = "O serviço de IA não respondeu agora. Tente novamente."


class DeepSeekIAProvider:
    nome = "deepseek"

    def __init__(self, settings: Settings, cliente: httpx.AsyncClient | None = None) -> None:
        self._base_url = settings.ia_base_url.rstrip("/")
        self._api_key = settings.ia_api_key
        self.modelo_padrao = settings.ia_modelo or MODELO_PADRAO
        self._cliente = cliente

    @retry(
        retry=retry_if_exception_type(httpx.TransportError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=0.5, max=4),
        reraise=True,
    )
    async def _requisitar(
        self, metodo: str, caminho: str, json_body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        cliente = self._cliente or httpx.AsyncClient(timeout=TIMEOUT)
        proprio = self._cliente is None
        try:
            resposta = await cliente.request(
                metodo,
                f"{self._base_url}{caminho}",
                json=json_body,
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
        finally:
            if proprio:
                await cliente.aclose()

        corpo: dict[str, Any] = resposta.json() if resposta.content else {}
        if resposta.status_code >= 400:
            erro = corpo.get("error")
            # Só o código e o tipo: a mensagem pode ecoar parte do prompt.
            log.error(
                "ia.erro_requisicao",
                status=resposta.status_code,
                caminho=caminho,
                tipo=erro.get("type") if isinstance(erro, dict) else None,
            )
            raise FalhaNaIA()
        return corpo

    async def completar(
        self, mensagens: Sequence[MensagemIA], *, modelo: str | None = None, max_tokens: int = 512
    ) -> RespostaIA:
        modelo_usado = modelo or self.modelo_padrao
        dados = await self._requisitar(
            "POST",
            "/chat/completions",
            {
                "model": modelo_usado,
                "messages": [{"role": m.papel, "content": m.conteudo} for m in mensagens],
                "max_tokens": max_tokens,
                "stream": False,
            },
        )
        escolhas = dados.get("choices") or []
        if not escolhas:
            log.error("ia.resposta_sem_escolhas", modelo=modelo_usado)
            raise FalhaNaIA()
        uso = dados.get("usage") or {}
        return RespostaIA(
            texto=str((escolhas[0].get("message") or {}).get("content") or ""),
            modelo=str(dados.get("model") or modelo_usado),
            tokens_entrada=int(uso.get("prompt_tokens") or 0),
            tokens_entrada_cache=int(uso.get("prompt_cache_hit_tokens") or 0),
            tokens_saida=int(uso.get("completion_tokens") or 0),
        )

    async def saldo_usd(self) -> Decimal | None:
        dados = await self._requisitar("GET", "/user/balance")
        for info in dados.get("balance_infos") or []:
            if info.get("currency") == "USD":
                try:
                    return Decimal(str(info.get("total_balance")))
                except InvalidOperation:
                    return None
        return None

    def preco(self, modelo: str, quando: datetime) -> PrecoModelo | None:
        pico = PRECOS_PICO.get(APELIDOS.get(modelo, modelo))
        if pico is None:
            return None
        return pico if eh_pico(quando) else pico.metade()
