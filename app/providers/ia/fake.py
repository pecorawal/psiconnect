"""IA falsa: responde sem rede e conta tokens por palavra.

Conta tokens de verdade (aproximados) para que o caminho de contabilização —
uso por sessão, custo, orçamento — seja exercitado nos testes e no dev igual
ao real.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal

from app.providers.base import MensagemIA, RespostaIA
from app.services.regras.custo_ia import PrecoModelo


def _tokens(texto: str) -> int:
    return max(1, len(texto.split()))


class FakeIAProvider:
    nome = "fake"
    modelo_padrao = "fake-1"

    def __init__(self) -> None:
        self.chamadas: list[Sequence[MensagemIA]] = []

    async def completar(
        self, mensagens: Sequence[MensagemIA], *, modelo: str | None = None, max_tokens: int = 512
    ) -> RespostaIA:
        self.chamadas.append(mensagens)
        ultima = mensagens[-1].conteudo if mensagens else ""
        texto = f"Resposta simulada para: {ultima[:80]}"
        return RespostaIA(
            texto=texto,
            modelo=modelo or self.modelo_padrao,
            tokens_entrada=sum(_tokens(m.conteudo) for m in mensagens),
            tokens_entrada_cache=0,
            tokens_saida=min(max_tokens, _tokens(texto)),
        )

    async def saldo_usd(self) -> Decimal | None:
        return None

    def preco(self, modelo: str, quando: datetime) -> PrecoModelo | None:
        return None
