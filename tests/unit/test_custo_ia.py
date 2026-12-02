"""Preço de uma chamada de IA: a conta e a tabela do DeepSeek por horário."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.core.config import Settings
from app.providers.ia.deepseek import DeepSeekIAProvider, eh_pico
from app.services.regras.custo_ia import PrecoModelo, custo_chamada

pytestmark = pytest.mark.unit

PRECO = PrecoModelo(Decimal("0.28"), Decimal("0.028"), Decimal("0.42"))
# 2026-12-02 é uma quarta-feira.
PICO = datetime(2026, 12, 2, 7, 30, tzinfo=UTC)
FORA_DO_PICO = datetime(2026, 12, 2, 14, 0, tzinfo=UTC)
SABADO_NO_HORARIO = datetime(2026, 12, 5, 7, 30, tzinfo=UTC)


class TestConta:
    def test_um_milhao_de_cada_tipo(self) -> None:
        assert custo_chamada(
            PRECO, tokens_entrada=1_000_000, tokens_entrada_cache=0, tokens_saida=1_000_000
        ) == Decimal("0.700000")

    def test_cache_sai_da_entrada_e_e_mais_barato(self) -> None:
        """Os provedores informam a entrada total; a parte em cache não paga duas vezes."""
        assert custo_chamada(
            PRECO, tokens_entrada=1000, tokens_entrada_cache=0, tokens_saida=0
        ) == Decimal("0.000280")
        assert custo_chamada(
            PRECO, tokens_entrada=1000, tokens_entrada_cache=500, tokens_saida=0
        ) == Decimal("0.000154")

    def test_cache_maior_que_a_entrada_nao_gera_credito(self) -> None:
        assert custo_chamada(
            PRECO, tokens_entrada=10, tokens_entrada_cache=50, tokens_saida=0
        ) == Decimal("0.000000")


class TestTabelaDeepSeek:
    def provedor(self) -> DeepSeekIAProvider:
        return DeepSeekIAProvider(
            Settings(ia_base_url="https://ia.teste", ia_api_key="x")  # notsecret
        )

    def test_horario_de_pico(self) -> None:
        assert eh_pico(PICO)
        assert not eh_pico(FORA_DO_PICO)
        assert not eh_pico(SABADO_NO_HORARIO)  # fim de semana é sempre fora do pico

    def test_flash_no_pico_e_fora(self) -> None:
        ia = self.provedor()
        assert ia.preco("deepseek-flash", PICO) == PrecoModelo(
            Decimal("0.3"), Decimal("0.006"), Decimal("1.2")
        )
        fora = ia.preco("deepseek-flash", FORA_DO_PICO)
        assert fora is not None
        assert fora.saida_usd_1m == Decimal("0.6")

    def test_pro_custa_mais(self) -> None:
        ia = self.provedor()
        pro = ia.preco("deepseek-v4-pro", PICO)
        assert pro is not None
        assert pro.saida_usd_1m == Decimal("3.96")

    def test_nome_antigo_cobra_como_flash(self) -> None:
        ia = self.provedor()
        assert ia.preco("deepseek-v4-flash", PICO) == ia.preco("deepseek-flash", PICO)

    def test_modelo_desconhecido_usa_a_reserva(self) -> None:
        assert self.provedor().preco("modelo-novo", PICO) is None

    def test_chamada_de_teste_fora_do_pico(self) -> None:
        """A do make ia-testar: 56 de entrada, 17 de saída no Flash."""
        preco = self.provedor().preco("deepseek-flash", FORA_DO_PICO)
        assert preco is not None
        assert custo_chamada(
            preco, tokens_entrada=56, tokens_entrada_cache=0, tokens_saida=17
        ) == Decimal("0.000019")
