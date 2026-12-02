"""Relatório mensal do uso de vídeo (V2), para a tela do admin."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tempo import limites_do_mes_local
from app.models import Sessao, StatusSessao
from app.services.parametros_service import ParametrosService
from app.services.regras.uso_video import CustoMensal, TabelaVideo, UsoSessao, custo_do_mes


@dataclass(frozen=True, slots=True)
class LinhaUso:
    """Uma sessão no relatório. Sem nome de ninguém: o custo não precisa disso."""

    sessao_id: uuid.UUID
    encerrada_em: datetime
    duracao_min: int | None
    uso: UsoSessao


@dataclass(frozen=True, slots=True)
class RelatorioVideo:
    ano: int
    mes: int
    tabela: TabelaVideo
    custo: CustoMensal
    sessoes: list[LinhaUso]


class UsoVideoService:
    def __init__(self, sessao: AsyncSession, parametros: ParametrosService) -> None:
        self.db = sessao
        self.parametros = parametros

    async def relatorio(self, ano: int, mes: int) -> RelatorioVideo:
        inicio, fim = limites_do_mes_local(ano, mes)
        linhas = [
            LinhaUso(
                sessao_id=s.id,
                encerrada_em=s.encerrada_em,
                duracao_min=s.duracao_real_min,
                uso=s.uso_video,
            )
            for s in (
                await self.db.execute(
                    select(Sessao)
                    .where(
                        Sessao.status == StatusSessao.ENCERRADA,
                        Sessao.encerrada_em >= inicio,
                        Sessao.encerrada_em < fim,
                    )
                    .order_by(Sessao.encerrada_em.desc())
                )
            )
            .scalars()
            .all()
            if s.encerrada_em is not None
        ]
        tabela = await self.parametros.tabela_video()
        return RelatorioVideo(
            ano=ano,
            mes=mes,
            tabela=tabela,
            custo=custo_do_mes((linha.uso for linha in linhas), tabela),
            sessoes=linhas,
        )
