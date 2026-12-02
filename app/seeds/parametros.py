"""Seed dos parâmetros de sistema.

Idempotente: só insere o que ainda não existe. Rodar de novo **não** sobrescreve
valores que o admin já ajustou pelo painel.
"""

from __future__ import annotations

from typing import Any, NamedTuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.tempo import agora_utc
from app.models.parametro import ChaveParametro, ParametroSistema


class Definicao(NamedTuple):
    chave: str
    valor: Any
    tipo: str
    descricao: str


def definicoes(s: Settings) -> list[Definicao]:
    return [
        Definicao(
            ChaveParametro.COMISSAO_PERCENTUAL,
            s.comissao_percentual_padrao,
            "decimal",
            "Percentual retido pela plataforma sobre cada atendimento concluído. "
            "As fontes originais divergiam (5% no funcionalidades.md, 3% no mapa "
            "mental) e o valor foi revisto para 12% para cobrir os custos de API "
            "por sessão e a infraestrutura; ver docs/adr/0005-comissao-parametrizavel.md.",
        ),
        Definicao(
            ChaveParametro.DURACAO_SESSAO_MIN,
            s.duracao_sessao_padrao_min,
            "int",
            "Duração padrão da sessão em minutos. O profissional pode sobrescrever.",
        ),
        Definicao(
            ChaveParametro.INTERVALO_ENTRE_SESSOES_MIN,
            s.intervalo_entre_sessoes_min,
            "int",
            "Intervalo mínimo entre duas sessões consecutivas do mesmo profissional.",
        ),
        Definicao(
            ChaveParametro.LIMITE_HORAS_DIA,
            s.limite_horas_dia_profissional,
            "int",
            "Máximo de HORAS de atendimento por dia por profissional (regra R1). "
            "Contado em minutos reais, não em número de consultas.",
        ),
        Definicao(
            ChaveParametro.LIMITE_SESSOES_SEMANA,
            s.limite_sessoes_semana_paciente,
            "int",
            "Máximo de sessões por semana por paciente (regra R2).",
        ),
        Definicao(
            ChaveParametro.SUGESTAO_MAX_SEMANA,
            s.sugestao_max_semana,
            "int",
            "Quantas vezes por semana a agenda sugere repetir o mesmo horário (R3).",
        ),
        Definicao(
            ChaveParametro.TOLERANCIA_ATRASO_MIN,
            s.tolerancia_atraso_min,
            "int",
            "Minutos de atraso do paciente sem penalização (R7).",
        ),
        Definicao(
            ChaveParametro.ANTECEDENCIA_LINK_MIN,
            s.antecedencia_link_min,
            "int",
            "Antecedência com que a sala é criada e o link enviado (R8).",
        ),
        Definicao(
            ChaveParametro.ANTECEDENCIA_CANCELAMENTO_GRATUITO_H,
            s.antecedencia_cancelamento_gratuito_h,
            "int",
            "Horas de antecedência para o paciente cancelar sem perder a sessão. "
            "Com menos que isso, o crédito é consumido (ADR 0014).",
        ),
        Definicao(
            ChaveParametro.JANELA_PONTUALIDADE_MIN,
            s.janela_pontualidade_min,
            "int",
            "Janela para o profissional ser considerado pontual e pontuar (R10).",
        ),
        Definicao(
            ChaveParametro.TTL_RESERVA_PAGAMENTO_MIN,
            s.ttl_reserva_pagamento_min,
            "int",
            "Tempo que o horário fica reservado enquanto o paciente paga. "
            "Expirado, o worker libera o slot.",
        ),
        Definicao(
            ChaveParametro.MAX_ESPECIALIDADES,
            s.max_especialidades_profissional,
            "int",
            "Máximo de especialidades por profissional (R4). O banco também "
            "garante isso via CHECK(ordem BETWEEN 1 AND 5) + UNIQUE.",
        ),
        Definicao(
            ChaveParametro.TAXA_PIX_PERCENTUAL,
            0.99,
            "decimal",
            "Taxa estimada do gateway para Pix, exibida no simulador de recebimento.",
        ),
        Definicao(
            ChaveParametro.TAXA_CREDITO_PERCENTUAL,
            4.98,
            "decimal",
            "Taxa estimada para cartão de crédito. É descontada do profissional, "
            "não da plataforma -- somada à comissão, define quanto ele perde por "
            "sessão e é o número que aparece no simulador de recebimento.",
        ),
        Definicao(
            ChaveParametro.TAXA_DEBITO_PERCENTUAL,
            1.99,
            "decimal",
            "Taxa estimada para cartão de débito.",
        ),
        Definicao(
            ChaveParametro.VIDEO_PRECO_PARTICIPANTE_MIN_USD,
            0.004,
            "decimal",
            "Preço do provedor de vídeo por participante-minuto, em dólar, cobrado "
            "acima da franquia. Uma sessão de 50 min com duas pessoas consome 100.",
        ),
        Definicao(
            ChaveParametro.VIDEO_FRANQUIA_MENSAL_MIN,
            10_000,
            "int",
            "Participante-minutos por mês incluídos no plano do provedor de vídeo.",
        ),
        Definicao(
            ChaveParametro.COTACAO_USD_BRL,
            5.5,
            "decimal",
            "Cotação do dólar usada só para estimar em reais o custo do vídeo. "
            "Atualize quando a diferença ficar relevante.",
        ),
        Definicao(
            ChaveParametro.INFRA_CUSTO_VPS_MENSAL_BRL,
            0,
            "decimal",
            "Mensalidade da VPS onde rodam os containers (app, worker, banco, "
            "MinIO, Prometheus, Grafana), em reais. Entra nos custos como 'infra'.",
        ),
        Definicao(
            ChaveParametro.INFRA_DISCO_GB,
            0,
            "int",
            "Tamanho do disco da VPS, em GB. Com ele, o painel mostra quanto banco "
            "e arquivos já ocupam. Zero = não informado.",
        ),
        Definicao(
            ChaveParametro.IA_PRECO_ENTRADA_USD_1M,
            0.3,
            "decimal",
            "Preço de reserva da IA por milhão de tokens de entrada, em dólar: só "
            "vale para modelo cuja tabela o provider não conhece (a do DeepSeek "
            "está no código). O saldo lido da conta mostra o gasto real.",
        ),
        Definicao(
            ChaveParametro.IA_PRECO_ENTRADA_CACHE_USD_1M,
            0.006,
            "decimal",
            "Preço de reserva por milhão de tokens de entrada servidos do cache.",
        ),
        Definicao(
            ChaveParametro.IA_PRECO_SAIDA_USD_1M,
            1.2,
            "decimal",
            "Preço de reserva por milhão de tokens gerados (saída), em dólar.",
        ),
        Definicao(
            ChaveParametro.IA_ORCAMENTO_MENSAL_USD,
            2.0,
            "decimal",
            "Teto de gasto com IA no mês, em dólar. Atingido, novas chamadas são "
            "recusadas até o mês virar ou o valor subir. Protege créditos curtos.",
        ),
        Definicao(
            ChaveParametro.ARMAZ_PRECO_GB_BANCO_USD,
            0,
            "decimal",
            "Custo mensal por GB do banco de dados, em dólar. Zero enquanto a "
            "hospedagem é a VPS própria (o disco entra no custo fixo da VPS); "
            "preencher se o banco for para um serviço gerenciado.",
        ),
        Definicao(
            ChaveParametro.ARMAZ_PRECO_GB_OBJETOS_USD,
            0.023,
            "decimal",
            "Custo mensal estimado por GB de arquivos (fotos, documentos) no storage S3, em dólar.",
        ),
    ]


async def semear_parametros(sessao: AsyncSession, settings: Settings) -> int:
    existentes = set((await sessao.execute(select(ParametroSistema.chave))).scalars().all())
    novos = 0
    for d in definicoes(settings):
        if d.chave in existentes:
            continue
        sessao.add(
            ParametroSistema(chave=d.chave, valor=d.valor, tipo=d.tipo, descricao=d.descricao)
        )
        novos += 1
    return novos


async def atualizar_parametros(
    sessao: AsyncSession, settings: Settings
) -> list[tuple[str, Any, Any]]:
    """Sobrescreve os parâmetros existentes com os valores do ambiente.

    Deliberadamente **separado** do seed: mudar a comissão ou um limite é uma
    decisão de negócio, não um efeito colateral de rodar `python -m app.seeds`.

    Não reprecifica nada do passado: ``CompraPlano.percentual_comissao_aplicado``
    congela o percentual no momento da compra (ADR 0005), então repasses já
    calculados seguem com o valor que valia na época.

    Devolve ``[(chave, valor_antigo, valor_novo)]`` do que mudou.
    """
    atuais = {p.chave: p for p in (await sessao.execute(select(ParametroSistema))).scalars().all()}
    mudancas: list[tuple[str, Any, Any]] = []

    for d in definicoes(settings):
        parametro = atuais.get(d.chave)
        if parametro is None:
            sessao.add(
                ParametroSistema(chave=d.chave, valor=d.valor, tipo=d.tipo, descricao=d.descricao)
            )
            mudancas.append((d.chave, None, d.valor))
            continue

        if str(parametro.valor) != str(d.valor):
            mudancas.append((d.chave, parametro.valor, d.valor))
            parametro.valor = d.valor
        parametro.descricao = d.descricao
        parametro.atualizado_em = agora_utc()

    await sessao.flush()
    return mudancas
