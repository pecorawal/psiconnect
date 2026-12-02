"""Quanto custa uma chamada de IA, pela tabela de preços do provedor.

Os provedores cobram por milhão de tokens, com três preços: entrada nova,
entrada que já estava no cache dele (bem mais barata) e saída. A estimativa
fica aqui, pura; o gasto real é conferido com o saldo da conta.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

MILHAO = Decimal(1_000_000)
SEIS_CASAS = Decimal("0.000001")


@dataclass(frozen=True, slots=True)
class TabelaIA:
    entrada_usd_1m: Decimal
    entrada_cache_usd_1m: Decimal
    saida_usd_1m: Decimal
    orcamento_mensal_usd: Decimal


def custo_chamada(
    tabela: TabelaIA, *, tokens_entrada: int, tokens_entrada_cache: int, tokens_saida: int
) -> Decimal:
    """Custo em dólar, com seis casas (uma chamada curta custa frações de centavo).

    ``tokens_entrada`` é o total de entrada, como os provedores informam; a
    parte do cache sai dele e é cobrada pelo preço menor.
    """
    cache = min(max(tokens_entrada_cache, 0), max(tokens_entrada, 0))
    nova = max(tokens_entrada, 0) - cache
    custo = (
        Decimal(nova) * tabela.entrada_usd_1m
        + Decimal(cache) * tabela.entrada_cache_usd_1m
        + Decimal(max(tokens_saida, 0)) * tabela.saida_usd_1m
    ) / MILHAO
    return custo.quantize(SEIS_CASAS, ROUND_HALF_UP)
