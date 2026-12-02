"""Apuração do uso de vídeo (V2).

No encerramento, a sessão guarda a nossa estimativa de minutos. O número que o
provedor vai cobrar só existe depois: ele consolida a reunião quando todos
saem. Esta tarefa espera um pouco depois do fim e pergunta.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.tempo import agora_utc
from app.models import Sessao, StatusSessao
from app.providers.base import VideoProvider

log = get_logger(__name__)

#: Folga depois do encerramento antes de perguntar ao provedor. Ele só fecha a
#: reunião quando o último participante sai, e a aba pode ficar aberta.
ESPERA_APOS_ENCERRAR = timedelta(minutes=15)
#: Depois disto sem resposta, desiste e fica com a estimativa.
DESISTE_APOS = timedelta(days=2)
LOTE = 50


async def apurar_uso(sessao: AsyncSession, video: VideoProvider) -> int:
    """Grava os participante-minutos medidos pelo provedor. Devolve quantas apurou.

    Uma falha do provedor numa sessão não impede as outras; a que falhou volta
    no próximo ciclo, até ``DESISTE_APOS``.
    """
    agora = agora_utc()
    pendentes = list(
        (
            await sessao.execute(
                select(Sessao)
                .where(
                    Sessao.status == StatusSessao.ENCERRADA,
                    Sessao.uso_video_apurado_em.is_(None),
                    Sessao.sala_nome.is_not(None),
                    Sessao.encerrada_em < agora - ESPERA_APOS_ENCERRAR,
                    Sessao.encerrada_em > agora - DESISTE_APOS,
                )
                .order_by(Sessao.encerrada_em)
                .limit(LOTE)
            )
        )
        .scalars()
        .all()
    )

    apuradas = 0
    for atendimento in pendentes:
        try:
            minutos = await video.participante_minutos(atendimento.sala_nome or "")
        except Exception:
            log.warning("video.uso_nao_apurado", sessao_id=str(atendimento.id))
            continue
        atendimento.minutos_video_provedor = minutos
        atendimento.uso_video_apurado_em = agora
        apuradas += 1
    await sessao.flush()
    return apuradas
