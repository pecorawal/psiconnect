"""Preço de uma chamada de IA pela tabela do provedor."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.services.regras.custo_ia import TabelaIA, custo_chamada

pytestmark = pytest.mark.unit

TABELA = TabelaIA(
    entrada_usd_1m=Decimal("0.28"),
    entrada_cache_usd_1m=Decimal("0.028"),
    saida_usd_1m=Decimal("0.42"),
    orcamento_mensal_usd=Decimal("2"),
)


def test_um_milhao_de_cada_tipo() -> None:
    assert custo_chamada(
        TABELA, tokens_entrada=1_000_000, tokens_entrada_cache=0, tokens_saida=1_000_000
    ) == Decimal("0.700000")


def test_cache_sai_da_entrada_e_e_mais_barato() -> None:
    """Os provedores informam a entrada total; a parte em cache não paga duas vezes."""
    tudo_novo = custo_chamada(TABELA, tokens_entrada=1000, tokens_entrada_cache=0, tokens_saida=0)
    metade_cache = custo_chamada(
        TABELA, tokens_entrada=1000, tokens_entrada_cache=500, tokens_saida=0
    )
    assert tudo_novo == Decimal("0.000280")
    assert metade_cache == Decimal("0.000154")


def test_chamada_de_teste_custa_fracao_de_centavo() -> None:
    """A conta do make ia-testar: 56 de entrada, 17 de saída."""
    assert custo_chamada(
        TABELA, tokens_entrada=56, tokens_entrada_cache=0, tokens_saida=17
    ) == Decimal("0.000023")


def test_cache_maior_que_a_entrada_nao_gera_credito() -> None:
    assert custo_chamada(
        TABELA, tokens_entrada=10, tokens_entrada_cache=50, tokens_saida=0
    ) == Decimal("0.000000")
