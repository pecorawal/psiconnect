"""Métricas do worker, num registro e numa porta próprios.

O worker é outro processo: não passa pelo ``/metrics`` do app. Ele expõe as
suas em ``127.0.0.1:WORKER_METRICAS_PORTA`` (só local; o Prometheus roda na
mesma máquina) e publica ali também os custos do mês, que custam consultas
demais para calcular a cada leitura do Prometheus.
"""

from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, start_http_server

from app.core.logging import get_logger
from app.services.custos_service import RelatorioCustos

log = get_logger(__name__)

REGISTRO = CollectorRegistry(auto_describe=True)

TAREFAS = Counter(
    "psiconnect_worker_tarefas_total",
    "Execuções de cada tarefa do worker, por resultado.",
    ["tarefa", "resultado"],
    registry=REGISTRO,
)
ITENS = Counter(
    "psiconnect_worker_itens_total",
    "Itens processados por tarefa (salas criadas, e-mails enviados...).",
    ["tarefa"],
    registry=REGISTRO,
)
DURACAO = Histogram(
    "psiconnect_worker_duracao_segundos",
    "Duração de cada tarefa.",
    ["tarefa"],
    buckets=(0.01, 0.05, 0.1, 0.5, 1, 5, 15, 60),
    registry=REGISTRO,
)
ULTIMO_CICLO = Gauge(
    "psiconnect_worker_ultimo_ciclo_timestamp",
    "Quando o último ciclo terminou (alerta: worker parado).",
    registry=REGISTRO,
)

# --- Custos do mês ----------------------------------------------------------

CUSTO_MES_USD = Gauge(
    "psiconnect_custo_mes_usd",
    "Custo estimado do mês corrente, por categoria (infra, ia, video, banco, arquivos).",
    ["categoria"],
    registry=REGISTRO,
)
COTACAO = Gauge(
    "psiconnect_cotacao_usd_brl", "Cotação usada nas estimativas em reais.", registry=REGISTRO
)
BANCO_BYTES = Gauge("psiconnect_banco_bytes", "Tamanho do banco de dados.", registry=REGISTRO)
TABELA_BYTES = Gauge(
    "psiconnect_banco_tabela_bytes",
    "Tamanho das maiores tabelas (com índices).",
    ["tabela"],
    registry=REGISTRO,
)
ARQUIVOS_BYTES = Gauge(
    "psiconnect_arquivos_bytes",
    "Bytes no storage de arquivos, por tipo de artefato.",
    ["tipo"],
    registry=REGISTRO,
)
ARQUIVOS_TOTAL = Gauge(
    "psiconnect_arquivos_total", "Objetos no storage de arquivos.", registry=REGISTRO
)
VIDEO_MINUTOS_MES = Gauge(
    "psiconnect_video_participante_minutos_mes",
    "Participante-minutos de vídeo no mês corrente.",
    registry=REGISTRO,
)
VIDEO_FRANQUIA = Gauge(
    "psiconnect_video_franquia_minutos", "Franquia mensal do provedor.", registry=REGISTRO
)
DISCO_BYTES = Gauge(
    "psiconnect_disco_capacidade_bytes",
    "Capacidade do disco da VPS (parâmetro infra.disco_vps_gb; 0 = não informado).",
    registry=REGISTRO,
)
OCUPADO_BYTES = Gauge(
    "psiconnect_disco_ocupado_bytes",
    "Banco + arquivos: o que cresce com o uso da plataforma.",
    registry=REGISTRO,
)
IA_GASTO_MES = Gauge(
    "psiconnect_ia_gasto_mes_usd", "Gasto estimado com IA no mês.", registry=REGISTRO
)
IA_ORCAMENTO_MES = Gauge(
    "psiconnect_ia_orcamento_mes_usd", "Teto de gasto com IA no mês.", registry=REGISTRO
)
IA_SALDO = Gauge(
    "psiconnect_ia_saldo_usd",
    "Saldo de créditos na conta do provedor de IA (valor real, lido da API).",
    registry=REGISTRO,
)
IA_CHAMADAS_MES = Gauge(
    "psiconnect_ia_chamadas_mes", "Chamadas de IA no mês corrente.", registry=REGISTRO
)


def iniciar_servidor(porta: int) -> None:
    if porta <= 0:
        return
    start_http_server(porta, addr="127.0.0.1", registry=REGISTRO)
    log.info("worker.metricas_expostas", porta=porta)


def publicar_custos(relatorio: RelatorioCustos) -> None:
    for categoria, valor in relatorio.custo_usd.items():
        CUSTO_MES_USD.labels(categoria).set(float(valor))
    COTACAO.set(float(relatorio.cotacao_usd_brl))
    BANCO_BYTES.set(relatorio.banco_bytes)
    DISCO_BYTES.set(relatorio.disco_bytes)
    OCUPADO_BYTES.set(relatorio.ocupado_bytes)
    TABELA_BYTES.clear()
    for tabela, tamanho in relatorio.tabelas_bytes.items():
        TABELA_BYTES.labels(tabela).set(tamanho)
    if relatorio.objetos is not None:
        ARQUIVOS_TOTAL.set(relatorio.objetos.objetos)
        ARQUIVOS_BYTES.clear()
        for tipo, tamanho in relatorio.objetos.bytes_por_tipo.items():
            ARQUIVOS_BYTES.labels(tipo).set(tamanho)
    VIDEO_MINUTOS_MES.set(relatorio.video.participante_minutos)
    VIDEO_FRANQUIA.set(relatorio.video.franquia_min)
    IA_GASTO_MES.set(float(relatorio.ia.custo_usd))
    IA_ORCAMENTO_MES.set(float(relatorio.ia.tabela.orcamento_mensal_usd))
    IA_CHAMADAS_MES.set(relatorio.ia.chamadas)
    if relatorio.ia.saldo_usd is not None:
        IA_SALDO.set(float(relatorio.ia.saldo_usd))
