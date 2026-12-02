"""Toda chamada de IA passa por aqui: mede, contabiliza e respeita o orçamento.

Os créditos são curtos. Por isso, antes de chamar, o serviço confere o gasto
do mês contra ``ia.orcamento_mensal_usd`` e recusa se o teto foi atingido; e
depois de chamar, grava tokens e custo em ``uso_ia`` (por sessão, quando há
uma) e nas métricas do Prometheus.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import metricas
from app.core.erros import ErroDominio
from app.core.logging import get_logger
from app.core.tempo import agora_utc, limites_do_mes_local, para_local
from app.models import ChaveParametro, UsoIA
from app.providers.base import IAProvider, MensagemIA, RespostaIA
from app.services.parametros_service import ParametrosService
from app.services.regras.custo_ia import TabelaIA, custo_chamada

log = get_logger(__name__)


class OrcamentoIAEsgotado(ErroDominio):
    codigo = "orcamento_ia_esgotado"
    status_http = 429
    mensagem_padrao = "O orçamento de IA deste mês acabou. Ajuste em Parâmetros para continuar."


class IAService:
    def __init__(self, sessao: AsyncSession, parametros: ParametrosService, ia: IAProvider) -> None:
        self.db = sessao
        self.parametros = parametros
        self.ia = ia

    async def tabela(self) -> TabelaIA:
        p = self.parametros
        return TabelaIA(
            entrada_usd_1m=await p.decimal(ChaveParametro.IA_PRECO_ENTRADA_USD_1M, Decimal("0.3")),
            entrada_cache_usd_1m=await p.decimal(
                ChaveParametro.IA_PRECO_ENTRADA_CACHE_USD_1M, Decimal("0.006")
            ),
            saida_usd_1m=await p.decimal(ChaveParametro.IA_PRECO_SAIDA_USD_1M, Decimal("1.2")),
            orcamento_mensal_usd=await p.decimal(
                ChaveParametro.IA_ORCAMENTO_MENSAL_USD, Decimal("2.0")
            ),
        )

    async def gasto_do_mes_usd(self) -> Decimal:
        hoje = para_local(agora_utc())
        inicio, fim = limites_do_mes_local(hoje.year, hoje.month)
        total = await self.db.scalar(
            select(func.coalesce(func.sum(UsoIA.custo_usd), 0)).where(
                UsoIA.ocorrido_em >= inicio, UsoIA.ocorrido_em < fim
            )
        )
        return Decimal(str(total or 0))

    async def completar(
        self,
        mensagens: Sequence[MensagemIA],
        *,
        finalidade: str,
        sessao_id: uuid.UUID | None = None,
        modelo: str | None = None,
        max_tokens: int = 512,
    ) -> RespostaIA:
        tabela = await self.tabela()
        if await self.gasto_do_mes_usd() >= tabela.orcamento_mensal_usd:
            metricas.IA_CHAMADAS.labels(
                modelo or self.ia.modelo_padrao, finalidade, "orcamento"
            ).inc()
            raise OrcamentoIAEsgotado()

        inicio = time.perf_counter()
        modelo_pedido = modelo or self.ia.modelo_padrao
        try:
            resposta = await self.ia.completar(mensagens, modelo=modelo, max_tokens=max_tokens)
        except Exception:
            duracao = time.perf_counter() - inicio
            metricas.IA_CHAMADAS.labels(modelo_pedido, finalidade, "erro").inc()
            self.db.add(
                UsoIA(
                    ocorrido_em=agora_utc(),
                    sessao_id=sessao_id,
                    finalidade=finalidade,
                    provedor=self.ia.nome,
                    modelo=modelo_pedido,
                    custo_usd=Decimal(0),
                    sucesso=False,
                    duracao_ms=int(duracao * 1000),
                )
            )
            await self.db.flush()
            raise

        duracao = time.perf_counter() - inicio
        # O provider sabe o preço do modelo (e do horário); sem isso, a reserva.
        preco = self.ia.preco(resposta.modelo, agora_utc()) or tabela.preco_padrao
        custo = custo_chamada(
            preco,
            tokens_entrada=resposta.tokens_entrada,
            tokens_entrada_cache=resposta.tokens_entrada_cache,
            tokens_saida=resposta.tokens_saida,
        )
        self.db.add(
            UsoIA(
                ocorrido_em=agora_utc(),
                sessao_id=sessao_id,
                finalidade=finalidade,
                provedor=self.ia.nome,
                modelo=resposta.modelo,
                tokens_entrada=resposta.tokens_entrada,
                tokens_entrada_cache=resposta.tokens_entrada_cache,
                tokens_saida=resposta.tokens_saida,
                custo_usd=custo,
                sucesso=True,
                duracao_ms=int(duracao * 1000),
            )
        )
        await self.db.flush()

        m = resposta.modelo
        metricas.IA_CHAMADAS.labels(m, finalidade, "ok").inc()
        metricas.IA_DURACAO.labels(m, finalidade).observe(duracao)
        metricas.IA_TOKENS.labels(m, finalidade, "entrada").inc(
            resposta.tokens_entrada - resposta.tokens_entrada_cache
        )
        metricas.IA_TOKENS.labels(m, finalidade, "entrada_cache").inc(resposta.tokens_entrada_cache)
        metricas.IA_TOKENS.labels(m, finalidade, "saida").inc(resposta.tokens_saida)
        metricas.IA_CUSTO_USD.labels(m, finalidade).inc(float(custo))
        log.info(
            "ia.chamada",
            finalidade=finalidade,
            modelo=m,
            tokens_entrada=resposta.tokens_entrada,
            tokens_saida=resposta.tokens_saida,
            custo_usd=str(custo),
        )
        return resposta
