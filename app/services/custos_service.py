"""Custos do mês num lugar só: IA, vídeo, banco de dados e arquivos.

Serve a tela ``/admin/financeiro/custos`` e o worker, que publica os mesmos
números para o Prometheus. Tudo é estimativa a partir de preços em
``ParametroSistema``; o saldo de IA lido da conta do provedor é o único número
real, e serve para conferir os outros.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.tempo import limites_do_mes_local
from app.models import ChaveParametro, UsoIA
from app.providers.base import IAProvider, StorageProvider, UsoArmazenamento
from app.services.ia_service import IAService
from app.services.parametros_service import ParametrosService
from app.services.regras.custo_ia import TabelaIA
from app.services.regras.uso_video import CustoMensal
from app.services.uso_video_service import UsoVideoService

log = get_logger(__name__)

GB = Decimal(1024**3)
CENTAVO = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class UsoIASessao:
    sessao_id: uuid.UUID
    chamadas: int
    tokens: int
    custo_usd: Decimal


@dataclass(frozen=True, slots=True)
class ResumoIA:
    chamadas: int
    falhas: int
    tokens_entrada: int
    tokens_saida: int
    custo_usd: Decimal
    tabela: TabelaIA
    saldo_usd: Decimal | None
    por_sessao: list[UsoIASessao]

    @property
    def orcamento_usado_pct(self) -> int:
        teto = self.tabela.orcamento_mensal_usd
        if teto <= 0:
            return 100
        return min(100, int(self.custo_usd * 100 / teto))


@dataclass(frozen=True, slots=True)
class RelatorioCustos:
    ano: int
    mes: int
    cotacao_usd_brl: Decimal
    ia: ResumoIA
    video: CustoMensal
    banco_bytes: int
    tabelas_bytes: dict[str, int]
    objetos: UsoArmazenamento | None
    custo_usd: dict[str, Decimal] = field(default_factory=dict)
    #: Capacidade do disco da VPS; 0 quando não informada.
    disco_bytes: int = 0

    @property
    def ocupado_bytes(self) -> int:
        """Banco + arquivos: o que cresce com o uso da plataforma."""
        return self.banco_bytes + (self.objetos.bytes if self.objetos else 0)

    @property
    def disco_usado_pct(self) -> int | None:
        if self.disco_bytes <= 0:
            return None
        return min(100, round(100 * self.ocupado_bytes / self.disco_bytes))

    @property
    def total_usd(self) -> Decimal:
        return sum(self.custo_usd.values(), Decimal(0))

    def em_reais(self, usd: Decimal) -> Decimal:
        return (usd * self.cotacao_usd_brl).quantize(CENTAVO, ROUND_HALF_UP)


class CustosService:
    def __init__(
        self,
        sessao: AsyncSession,
        parametros: ParametrosService,
        ia: IAProvider,
        armazenamento: StorageProvider,
    ) -> None:
        self.db = sessao
        self.parametros = parametros
        self.ia = ia
        self.armazenamento = armazenamento

    async def relatorio(
        self, ano: int, mes: int, *, consultar_saldo: bool = True
    ) -> RelatorioCustos:
        inicio, fim = limites_do_mes_local(ano, mes)
        p = self.parametros

        resumo_ia = await self._ia(inicio, fim, consultar_saldo=consultar_saldo)
        video = (await UsoVideoService(self.db, p).relatorio(ano, mes)).custo
        banco_bytes = int(
            await self.db.scalar(text("SELECT pg_database_size(current_database())")) or 0
        )
        tabelas = {
            str(nome): int(tamanho)
            for nome, tamanho in (
                await self.db.execute(
                    text(
                        "SELECT relname, pg_total_relation_size(relid) FROM pg_statio_user_tables "
                        "ORDER BY 2 DESC LIMIT 10"
                    )
                )
            ).all()
        }
        try:
            objetos: UsoArmazenamento | None = await self.armazenamento.uso()
        except Exception:
            # Storage fora do ar não pode derrubar o relatório inteiro.
            log.warning("custos.armazenamento_indisponivel")
            objetos = None

        preco_banco = await p.decimal(ChaveParametro.ARMAZ_PRECO_GB_BANCO_USD, Decimal("0.125"))
        preco_objetos = await p.decimal(ChaveParametro.ARMAZ_PRECO_GB_OBJETOS_USD, Decimal("0.023"))
        cotacao = await p.decimal(ChaveParametro.COTACAO_USD_BRL, Decimal("5.5"))
        vps_brl = await p.decimal(ChaveParametro.INFRA_CUSTO_VPS_MENSAL_BRL, Decimal(0))
        custo = {
            # A VPS é custo fixo, cobrado em reais: entra convertido.
            "infra": (vps_brl / cotacao if cotacao > 0 else Decimal(0)).quantize(
                CENTAVO, ROUND_HALF_UP
            ),
            "ia": resumo_ia.custo_usd.quantize(CENTAVO, ROUND_HALF_UP),
            "video": video.custo_usd,
            "banco": (Decimal(banco_bytes) / GB * preco_banco).quantize(CENTAVO, ROUND_HALF_UP),
            "arquivos": (Decimal(objetos.bytes if objetos else 0) / GB * preco_objetos).quantize(
                CENTAVO, ROUND_HALF_UP
            ),
        }
        return RelatorioCustos(
            ano=ano,
            mes=mes,
            cotacao_usd_brl=cotacao,
            ia=resumo_ia,
            video=video,
            banco_bytes=banco_bytes,
            tabelas_bytes=tabelas,
            objetos=objetos,
            custo_usd=custo,
            disco_bytes=await p.inteiro(ChaveParametro.INFRA_DISCO_GB, 0) * 1024**3,
        )

    async def _ia(self, inicio: object, fim: object, *, consultar_saldo: bool) -> ResumoIA:
        no_mes = (UsoIA.ocorrido_em >= inicio, UsoIA.ocorrido_em < fim)
        totais = (
            await self.db.execute(
                select(
                    func.count(),
                    func.count().filter(UsoIA.sucesso.is_(False)),
                    func.coalesce(func.sum(UsoIA.tokens_entrada), 0),
                    func.coalesce(func.sum(UsoIA.tokens_saida), 0),
                    func.coalesce(func.sum(UsoIA.custo_usd), 0),
                ).where(*no_mes)
            )
        ).one()
        por_sessao = [
            UsoIASessao(
                sessao_id=sessao_id,
                chamadas=int(chamadas),
                tokens=int(tokens),
                custo_usd=Decimal(str(custo)),
            )
            for sessao_id, chamadas, tokens, custo in (
                await self.db.execute(
                    select(
                        UsoIA.sessao_id,
                        func.count(),
                        func.sum(UsoIA.tokens_entrada + UsoIA.tokens_saida),
                        func.sum(UsoIA.custo_usd),
                    )
                    .where(*no_mes, UsoIA.sessao_id.is_not(None))
                    .group_by(UsoIA.sessao_id)
                    .order_by(func.sum(UsoIA.custo_usd).desc())
                    .limit(50)
                )
            ).all()
        ]
        saldo: Decimal | None = None
        if consultar_saldo:
            try:
                saldo = await self.ia.saldo_usd()
            except Exception:
                log.warning("custos.saldo_ia_indisponivel")
        return ResumoIA(
            chamadas=int(totais[0]),
            falhas=int(totais[1]),
            tokens_entrada=int(totais[2]),
            tokens_saida=int(totais[3]),
            custo_usd=Decimal(str(totais[4])),
            tabela=await IAService(self.db, self.parametros, self.ia).tabela(),
            saldo_usd=saldo,
            por_sessao=por_sessao,
        )
