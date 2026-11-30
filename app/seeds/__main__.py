"""Ponto de entrada do seed.

    python -m app.seeds           # taxonomias, planos, parâmetros, termos
    python -m app.seeds --demo    # + usuários e dados de demonstração
    python -m app.seeds --publicar-termos  # nova versão dos termos alterados

Idempotente: pode rodar quantas vezes for preciso.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from app.core.config import get_settings
from app.core.logging import configurar_logging, get_logger
from app.db.sessao import fechar_engine, get_sessionmaker, init_engine
from app.seeds.demo import semear_demo
from app.seeds.especialidades import semear_especialidades
from app.seeds.papeis import semear_papeis
from app.seeds.parametros import atualizar_parametros, semear_parametros
from app.seeds.planos import semear_planos
from app.seeds.sintomas import semear_sintomas
from app.seeds.termos import publicar_termos_alterados, semear_termos

log = get_logger(__name__)


async def executar(com_demo: bool, atualizar: bool = False, publicar_termos: bool = False) -> None:
    settings = get_settings()
    configurar_logging(settings)
    init_engine(settings)

    async with get_sessionmaker()() as sessao, sessao.begin():
        if atualizar:
            # Sobrescreve valores já gravados: é uma decisão de negócio, por
            # isso exige a flag explícita.
            for chave, antes, depois in await atualizar_parametros(sessao, settings):
                log.warning("seed.parametro_alterado", chave=chave, antes=antes, depois=depois)
        log.info("seed.parametros", novos=await semear_parametros(sessao, settings))
        log.info("seed.papeis", novos=await semear_papeis(sessao))
        # Ordem importa: sintomas apontam para especialidades.
        log.info("seed.especialidades", novos=await semear_especialidades(sessao))
        sintomas, ligacoes = await semear_sintomas(sessao)
        log.info("seed.sintomas", novos=sintomas, ligacoes=ligacoes)
        log.info("seed.planos", novos=await semear_planos(sessao))
        log.info("seed.termos", novos=await semear_termos(sessao))
        if publicar_termos:
            # Texto novo exige novo aceite: é decisão do dono do produto.
            for tipo, versao in await publicar_termos_alterados(sessao):
                log.warning("seed.termo_publicado", tipo=tipo.value, versao=versao)

        if com_demo:
            if settings.eh_producao:
                raise SystemExit("Recusando semear dados de demonstração em produção.")
            resumo = await semear_demo(sessao)
            log.info("seed.demo", **resumo)

    await fechar_engine()

    # Fora de produção o bucket do MinIO é criado aqui (privado e idempotente),
    # para que um ambiente recém-montado funcione sem passo manual. Em produção
    # o bucket vem da infraestrutura, com política e criptografia próprias.
    if settings.armazenamento_provider == "s3" and not settings.eh_producao:
        from app.providers.armazenamento.s3 import S3StorageProvider

        await S3StorageProvider(settings).garantir_bucket()
        log.info("seed.bucket", bucket=settings.s3_bucket)

    log.info("seed.concluido")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.seeds")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="cria usuários e dados de demonstração (bloqueado em produção)",
    )
    parser.add_argument(
        "--atualizar-parametros",
        action="store_true",
        help=(
            "sobrescreve os parâmetros de sistema já gravados com os valores do "
            "ambiente (comissão, limites). Não reprecifica compras passadas."
        ),
    )
    parser.add_argument(
        "--publicar-termos",
        action="store_true",
        help=(
            "publica nova versão de cada termo cujo texto no código difere do "
            "vigente. Os aceites antigos continuam valendo para o texto que provam."
        ),
    )
    args = parser.parse_args()
    asyncio.run(
        executar(
            com_demo=args.demo,
            atualizar=args.atualizar_parametros,
            publicar_termos=args.publicar_termos,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
