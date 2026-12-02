"""Contas do uso de vídeo (V2): minutos cobrados, franquia e custo."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.services.regras.uso_video import TabelaVideo, UsoSessao, custo_do_mes, minutos_cobrados

pytestmark = pytest.mark.unit

INICIO = datetime(2026, 12, 2, 14, 0, tzinfo=UTC)
TABELA = TabelaVideo(
    preco_participante_minuto_usd=Decimal("0.004"),
    franquia_mensal_min=10_000,
    cotacao_usd_brl=Decimal("5.5"),
)


class TestMinutosCobrados:
    def test_arredonda_para_cima_como_o_provedor(self) -> None:
        assert minutos_cobrados(INICIO, INICIO + timedelta(minutes=49, seconds=1)) == 50

    def test_minuto_exato_nao_vira_dois(self) -> None:
        assert minutos_cobrados(INICIO, INICIO + timedelta(minutes=50)) == 50

    def test_quem_nao_entrou_nao_tem_minutos(self) -> None:
        """Ausência não é zero: o relatório mostra "—", não "0"."""
        assert minutos_cobrados(None, INICIO) is None

    def test_relogio_invertido_nao_da_negativo(self) -> None:
        assert minutos_cobrados(INICIO, INICIO - timedelta(minutes=1)) == 0


class TestUsoSessao:
    def test_estimativa_soma_os_dois(self) -> None:
        uso = UsoSessao(minutos_profissional=52, minutos_paciente=50, minutos_provedor=None)
        assert uso.participante_minutos == 102
        assert not uso.medido_pelo_provedor

    def test_medicao_do_provedor_prevalece(self) -> None:
        uso = UsoSessao(minutos_profissional=52, minutos_paciente=50, minutos_provedor=97)
        assert uso.participante_minutos == 97
        assert uso.medido_pelo_provedor

    def test_provedor_dizendo_zero_vale_zero(self) -> None:
        """Zero medido é dado; só ``None`` cai para a estimativa."""
        uso = UsoSessao(minutos_profissional=52, minutos_paciente=None, minutos_provedor=0)
        assert uso.participante_minutos == 0


class TestCustoDoMes:
    def test_dentro_da_franquia_sai_de_graca(self) -> None:
        usos = [UsoSessao(50, 50, None)] * 100  # 10.000 min: a franquia exata
        custo = custo_do_mes(usos, TABELA)
        assert custo.participante_minutos == 10_000
        assert custo.excedente_min == 0
        assert custo.custo_usd == Decimal("0.00")
        assert custo.franquia_usada_pct == 100

    def test_excedente_e_cobrado_em_dolar_e_convertido(self) -> None:
        """A conta da doc: 100 min acima da franquia = US$ 0,40 = R$ 2,20."""
        usos = [UsoSessao(50, 50, None)] * 101
        custo = custo_do_mes(usos, TABELA)
        assert custo.excedente_min == 100
        assert custo.custo_usd == Decimal("0.40")
        assert custo.custo_brl == Decimal("2.20")
        assert custo.custo_medio_sessao_brl == Decimal("0.02")
        assert custo.minutos_por_sessao == 100

    def test_conta_quantas_vieram_do_provedor(self) -> None:
        custo = custo_do_mes([UsoSessao(50, 50, 98), UsoSessao(50, 50, None)], TABELA)
        assert custo.participante_minutos == 198
        assert custo.medidos_pelo_provedor == 1

    def test_mes_vazio(self) -> None:
        custo = custo_do_mes([], TABELA)
        assert custo.sessoes == 0
        assert custo.custo_medio_sessao_brl == Decimal("0.00")
        assert custo.minutos_por_sessao == 0
        assert custo.franquia_usada_pct == 0
