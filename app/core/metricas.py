"""Métricas no formato do Prometheus.

Toda rota é medida pelo ``MetricasHTTP`` (contagem, latência e erros por rota),
sem precisar lembrar de instrumentar endpoint a endpoint: a rota nova já nasce
com métrica. O que é de negócio ou de custo (minutos de vídeo, tokens de IA,
tamanho do banco e do bucket) é registrado onde acontece, com as métricas
declaradas aqui — um lugar só para ler o que existe.

Rótulos usam o **molde** da rota (``/sessao/{agendamento_id}/sala``), nunca o
caminho real: um id por rótulo explodiria o número de séries e poria
identificador de paciente no Prometheus.
"""

from __future__ import annotations

import hmac
import time
from typing import Any

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REGISTRO = CollectorRegistry(auto_describe=True)

# --- HTTP ------------------------------------------------------------------

HTTP_REQUISICOES = Counter(
    "psiconnect_http_requisicoes_total",
    "Requisições HTTP atendidas, por rota, método e classe de status.",
    ["metodo", "rota", "status"],
    registry=REGISTRO,
)
HTTP_DURACAO = Histogram(
    "psiconnect_http_duracao_segundos",
    "Tempo até a resposta terminar, por rota.",
    ["metodo", "rota"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
    registry=REGISTRO,
)
HTTP_EM_ANDAMENTO = Gauge(
    "psiconnect_http_em_andamento",
    "Requisições sendo atendidas agora (streams SSE contam enquanto abertos).",
    registry=REGISTRO,
)

# --- Negócio e custo -------------------------------------------------------

IA_TOKENS = Counter(
    "psiconnect_ia_tokens_total",
    "Tokens consumidos na IA generativa, por modelo, finalidade e tipo.",
    ["modelo", "finalidade", "tipo"],
    registry=REGISTRO,
)
IA_CUSTO_USD = Counter(
    "psiconnect_ia_custo_usd_total",
    "Custo estimado das chamadas de IA, em dólar, pela tabela de preços.",
    ["modelo", "finalidade"],
    registry=REGISTRO,
)
IA_CHAMADAS = Counter(
    "psiconnect_ia_chamadas_total",
    "Chamadas à IA, por modelo, finalidade e resultado.",
    ["modelo", "finalidade", "resultado"],
    registry=REGISTRO,
)
IA_DURACAO = Histogram(
    "psiconnect_ia_duracao_segundos",
    "Tempo de resposta da IA.",
    ["modelo", "finalidade"],
    buckets=(0.5, 1, 2.5, 5, 10, 20, 40, 80, 160),
    registry=REGISTRO,
)

ROTA_SEM_MOLDE = "sem_rota"


def _molde_da_rota(scope: Scope) -> str:
    """O molde da rota que atendeu, ou um rótulo fixo para 404 e estáticos.

    Caminho que não casou com rota nenhuma vira ``sem_rota``: um robô
    varrendo URLs aleatórias não pode criar uma série por URL.
    """
    rota = scope.get("route")
    molde = getattr(rota, "path_format", None) or getattr(rota, "path", None)
    if molde:
        return str(molde)
    if str(scope.get("path", "")).startswith("/static/"):
        return "/static"
    return ROTA_SEM_MOLDE


class MetricasHTTP:
    """Middleware ASGI puro (não ``BaseHTTPMiddleware``).

    Puro para medir o tempo até o **último byte** — um stream SSE de 15
    minutos aparece como tal — e para não entrar no caminho do corpo da
    resposta.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("path") == "/metrics":
            await self.app(scope, receive, send)
            return

        inicio = time.perf_counter()
        status = 500

        async def enviar(mensagem: Message) -> None:
            nonlocal status
            if mensagem["type"] == "http.response.start":
                status = int(mensagem["status"])
            await send(mensagem)

        HTTP_EM_ANDAMENTO.inc()
        try:
            await self.app(scope, receive, enviar)
        finally:
            HTTP_EM_ANDAMENTO.dec()
            rota = _molde_da_rota(scope)
            metodo = str(scope.get("method", ""))
            HTTP_REQUISICOES.labels(metodo, rota, f"{status // 100}xx").inc()
            HTTP_DURACAO.labels(metodo, rota).observe(time.perf_counter() - inicio)


def resposta_metricas(request: Request, token_esperado: str) -> Response:
    """``/metrics`` só com o bearer configurado; sem configuração, não existe.

    404 em vez de 401 quando falta o token: quem não deve ler não precisa
    saber que a rota existe.
    """
    if not token_esperado:
        return Response(status_code=404)
    enviado = request.headers.get("authorization", "")
    if not hmac.compare_digest(enviado.encode(), f"Bearer {token_esperado}".encode()):
        return Response(status_code=404)
    return Response(generate_latest(REGISTRO), media_type=CONTENT_TYPE_LATEST)


def amostras(nome: str, **rotulos: Any) -> float:
    """Valor somado de uma métrica com esses rótulos. Para testes e relatórios."""
    total = 0.0
    for metrica in REGISTRO.collect():
        for amostra in metrica.samples:
            if amostra.name != nome:
                continue
            if all(amostra.labels.get(k) == str(v) for k, v in rotulos.items()):
                total += amostra.value
    return total


# --- Transcrição (ADR 0019) --------------------------------------------------

TRANSCRICAO_BLOCOS = Counter(
    "psiconnect_transcricao_blocos_total",
    "Blocos de áudio recebidos para transcrever, por resultado.",
    ["resultado"],
    registry=REGISTRO,
)
TRANSCRICAO_AUDIO_SEGUNDOS = Counter(
    "psiconnect_transcricao_audio_segundos_total",
    "Segundos de áudio transcritos (e descartados).",
    ["provedor"],
    registry=REGISTRO,
)
TRANSCRICAO_PROCESSAMENTO = Histogram(
    "psiconnect_transcricao_processamento_segundos",
    "Tempo para transcrever um bloco. Dividido pela duração do bloco, diz se a "
    "CPU da VPS dá conta das sessões simultâneas.",
    ["provedor"],
    buckets=(0.25, 0.5, 1, 2, 4, 8, 15, 30, 60),
    registry=REGISTRO,
)
TRANSCRICAO_TRECHOS = Counter(
    "psiconnect_transcricao_trechos_total",
    "Falas gravadas (cifradas), por falante.",
    ["falante"],
    registry=REGISTRO,
)
