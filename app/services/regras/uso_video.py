"""Uso e custo do vídeo — V2.

O daily.co cobra por **participante-minuto**: uma sessão de 50 min com duas
pessoas consome 100. O plano dá uma franquia mensal (10.000) e cobra o
excedente em dólar. Estas contas ficam aqui, puras, porque é delas que sai a
decisão de trocar o provedor por um servidor próprio (06-integracoes.md).

Duas fontes de minutos, nesta ordem de confiança:

1. **o provedor** — o que ele mede e vai cobrar, consultado pelo worker depois
   que a sessão termina;
2. **a estimativa** — calculada por nós no encerramento, da entrada de cada um
   até o fim. Cobre o provedor fake e o intervalo até o worker apurar.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from app.core.tempo import para_utc

CENTAVO = Decimal("0.01")


def minutos_cobrados(inicio: datetime | None, fim: datetime | None) -> int | None:
    """Minutos de um participante, arredondados para cima, como o provedor cobra.

    ``None`` quando ele não chegou a entrar: não é zero, é ausência.
    """
    if inicio is None or fim is None:
        return None
    segundos = (para_utc(fim) - para_utc(inicio)).total_seconds()
    return max(0, math.ceil(segundos / 60))


@dataclass(frozen=True, slots=True)
class UsoSessao:
    """Os minutos de uma sessão já encerrada."""

    minutos_profissional: int | None
    minutos_paciente: int | None
    minutos_provedor: int | None

    @property
    def estimado(self) -> int:
        return (self.minutos_profissional or 0) + (self.minutos_paciente or 0)

    @property
    def participante_minutos(self) -> int:
        """O que vale para a conta: o medido pelo provedor, senão a estimativa."""
        return self.minutos_provedor if self.minutos_provedor is not None else self.estimado

    @property
    def medido_pelo_provedor(self) -> bool:
        return self.minutos_provedor is not None


@dataclass(frozen=True, slots=True)
class TabelaVideo:
    preco_participante_minuto_usd: Decimal
    franquia_mensal_min: int
    cotacao_usd_brl: Decimal


@dataclass(frozen=True, slots=True)
class CustoMensal:
    sessoes: int
    participante_minutos: int
    medidos_pelo_provedor: int
    franquia_min: int
    excedente_min: int
    custo_usd: Decimal
    custo_brl: Decimal

    @property
    def franquia_usada_pct(self) -> int:
        if self.franquia_min <= 0:
            return 100
        return min(100, round(100 * self.participante_minutos / self.franquia_min))

    @property
    def custo_medio_sessao_brl(self) -> Decimal:
        """Custo médio só do excedente: dentro da franquia, a sessão sai de graça."""
        if not self.sessoes:
            return Decimal("0.00")
        return (self.custo_brl / self.sessoes).quantize(CENTAVO, ROUND_HALF_UP)

    @property
    def minutos_por_sessao(self) -> int:
        return round(self.participante_minutos / self.sessoes) if self.sessoes else 0


def custo_do_mes(usos: Iterable[UsoSessao], tabela: TabelaVideo) -> CustoMensal:
    lista = list(usos)
    total = sum(u.participante_minutos for u in lista)
    excedente = max(0, total - tabela.franquia_mensal_min)
    usd = (excedente * tabela.preco_participante_minuto_usd).quantize(CENTAVO, ROUND_HALF_UP)
    brl = (usd * tabela.cotacao_usd_brl).quantize(CENTAVO, ROUND_HALF_UP)
    return CustoMensal(
        sessoes=len(lista),
        participante_minutos=total,
        medidos_pelo_provedor=sum(1 for u in lista if u.medido_pelo_provedor),
        franquia_min=tabela.franquia_mensal_min,
        excedente_min=excedente,
        custo_usd=usd,
        custo_brl=brl,
    )
