"""Testa a IA configurada com uma chamada curta e mostra quanto custou.

    python -m app.ferramentas.testar_ia            # ou: make ia-testar
    python -m app.ferramentas.testar_ia --sessao <uuid>

Usa crédito de verdade quando ``IA_PROVIDER=deepseek`` — pouco (uma pergunta
de uma linha, resposta de até 60 tokens) — e passa pelo ``IAService``: a
chamada fica registrada em ``uso_ia`` e conta no orçamento do mês. O prompt é
sintético; nunca use dado de paciente aqui.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid

from app.core.config import get_settings
from app.core.logging import configurar_logging
from app.db.sessao import fechar_engine, get_sessionmaker, init_engine
from app.providers.base import MensagemIA
from app.providers.registry import montar_providers
from app.services.ia_service import IAService
from app.services.parametros_service import ParametrosService


async def executar(sessao_id: uuid.UUID | None) -> int:
    settings = get_settings()
    configurar_logging(settings)
    init_engine(settings)
    ia = montar_providers(settings).ia
    try:
        antes = await ia.saldo_usd()
        async with get_sessionmaker()() as sessao, sessao.begin():
            servico = IAService(sessao, ParametrosService(sessao, settings), ia)
            resposta = await servico.completar(
                [
                    MensagemIA("system", "Responda em português, em uma frase curta."),
                    MensagemIA("user", "Diga olá e confirme que a conexão funciona."),
                ],
                finalidade="teste",
                sessao_id=sessao_id,
                max_tokens=60,
            )
            gasto_mes = await servico.gasto_do_mes_usd()
            tabela = await servico.tabela()
        depois = await ia.saldo_usd()
    finally:
        await fechar_engine()

    print(f"Provedor: {ia.nome} · modelo: {resposta.modelo}")
    print(f"Resposta: {resposta.texto.strip()}")
    print(
        f"Tokens: entrada {resposta.tokens_entrada} "
        f"(cache {resposta.tokens_entrada_cache}), saída {resposta.tokens_saida}"
    )
    print(
        f"Gasto de IA no mês (estimado): US$ {gasto_mes:.6f} de US$ {tabela.orcamento_mensal_usd}"
    )
    if antes is not None and depois is not None:
        print(f"Saldo na conta: US$ {antes} -> US$ {depois} (o provedor pode demorar a descontar)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.ferramentas.testar_ia")
    parser.add_argument("--sessao", type=uuid.UUID, help="atribui o uso a esta sessão")
    args = parser.parse_args()
    return asyncio.run(executar(args.sessao))


if __name__ == "__main__":
    sys.exit(main())
