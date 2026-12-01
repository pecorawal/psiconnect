"""O lado do profissional num cancelamento (ADR 0014).

Quando o paciente cancela, o horário volta para a agenda na hora, e o
profissional vê no painel uma observação de que aquele horário foi cancelado.
Por padrão o slot fica livre para outro paciente. Se o profissional não quiser
receber alguém diferente ali, ele **trava** o horário: vira um
``BloqueioAgenda`` com o mesmo intervalo, que some dos slots e que o
``reservar`` recusa.

Quando é o profissional quem cancela (N6), ele pode travar o mesmo horário
no ato, para ninguém marcar ali o tempo que ele acabou de dizer que não tem.

Travar não reserva o horário para o paciente que cancelou. Bloqueado é
bloqueado para todo mundo; se for para remarcar com o mesmo paciente, o
profissional libera e ele marca.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import exists, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.erros import ErroDominio, NaoEncontrado
from app.core.logging import get_logger
from app.core.tempo import TZ_BR, agora_utc, dia_local
from app.models import (
    STATUS_OCUPAM_AGENDA,
    Agendamento,
    BloqueioAgenda,
    CreditoSessao,
    StatusAgendamento,
    StatusCredito,
)

log = get_logger(__name__)

MOTIVO_TRAVA = "Travado após cancelamento do paciente"

#: Cancelamentos cujo horário o profissional pode travar.
CANCELADOS = (StatusAgendamento.CANCELADO_PACIENTE, StatusAgendamento.CANCELADO_PROFISSIONAL)


class HorarioJaReservado(ErroDominio):
    codigo = "horario_ja_reservado"
    status_http = 409
    mensagem_padrao = "Outro paciente já reservou este horário; não dá mais para travá-lo."


@dataclass(frozen=True, slots=True)
class CancelamentoNaAgenda:
    agendamento_id: uuid.UUID
    paciente_nome: str
    inicio_utc: datetime
    fim_utc: datetime
    #: Cancelou com a antecedência mínima e a sessão voltou ao saldo dele.
    a_tempo: bool
    travado: bool
    #: Outro paciente já ocupou o horário.
    reocupado: bool
    #: Falso quando quem cancelou foi o próprio profissional (N6).
    pelo_paciente: bool = True


class CancelamentoService:
    def __init__(self, sessao: AsyncSession) -> None:
        self.sessao = sessao

    async def do_profissional(self, profissional_id: uuid.UUID) -> list[CancelamentoNaAgenda]:
        """Cancelamentos em horários que ainda não passaram, do paciente ou dele."""
        cancelados = (
            (
                await self.sessao.execute(
                    select(Agendamento)
                    .where(
                        Agendamento.profissional_id == profissional_id,
                        Agendamento.status.in_(CANCELADOS),
                        Agendamento.inicio_utc > agora_utc(),
                    )
                    .order_by(Agendamento.inicio_utc)
                    .limit(20)
                )
            )
            .unique()
            .scalars()
            .all()
        )
        resultado = []
        for a in cancelados:
            # Cancelamento tardio deixa o crédito consumido e preso à consulta;
            # o a tempo devolve e solta. Lido do crédito, não recalculado com o
            # parâmetro de hoje, que o admin pode ter mudado depois.
            consumido = await self.sessao.scalar(
                select(
                    exists().where(
                        CreditoSessao.agendamento_id == a.id,
                        CreditoSessao.status == StatusCredito.CONSUMIDO,
                    )
                )
            )
            resultado.append(
                CancelamentoNaAgenda(
                    agendamento_id=a.id,
                    paciente_nome=a.paciente.usuario.primeiro_nome,
                    inicio_utc=a.inicio_utc,
                    fim_utc=a.fim_utc,
                    a_tempo=not consumido,
                    travado=await self._trava(a) is not None,
                    reocupado=await self._reocupado(a),
                    pelo_paciente=a.status is StatusAgendamento.CANCELADO_PACIENTE,
                )
            )
        return resultado

    async def travar(self, profissional_id: uuid.UUID, agendamento_id: uuid.UUID) -> None:
        agendamento = await self._cancelado_do_profissional(profissional_id, agendamento_id)
        # Mesmo lock do ``reservar``: sem ele, uma reserva e uma trava
        # simultâneas passariam as duas pela checagem.
        dia = dia_local(agendamento.inicio_utc, TZ_BR).isoformat()
        await self.sessao.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:chave, 0))"),
            {"chave": f"prof_dia:{profissional_id}:{dia}"},
        )
        if await self._trava(agendamento) is not None:
            return
        if await self._reocupado(agendamento):
            raise HorarioJaReservado()
        self.sessao.add(
            BloqueioAgenda(
                profissional_id=profissional_id,
                inicio_utc=agendamento.inicio_utc,
                fim_utc=agendamento.fim_utc,
                motivo=MOTIVO_TRAVA,
            )
        )
        await self.sessao.flush()
        log.info("agenda.horario_travado", agendamento_id=str(agendamento.id))

    async def liberar(self, profissional_id: uuid.UUID, agendamento_id: uuid.UUID) -> None:
        agendamento = await self._cancelado_do_profissional(profissional_id, agendamento_id)
        trava = await self._trava(agendamento)
        if trava is not None:
            await self.sessao.delete(trava)
            await self.sessao.flush()
            log.info("agenda.horario_liberado", agendamento_id=str(agendamento.id))

    # --- Internos -----------------------------------------------------------

    async def _cancelado_do_profissional(
        self, profissional_id: uuid.UUID, agendamento_id: uuid.UUID
    ) -> Agendamento:
        agendamento = await self.sessao.get(Agendamento, agendamento_id)
        if (
            agendamento is None
            or agendamento.profissional_id != profissional_id
            or agendamento.status not in CANCELADOS
            or agendamento.inicio_utc <= agora_utc()
        ):
            raise NaoEncontrado("Cancelamento não encontrado.")
        return agendamento

    async def _trava(self, agendamento: Agendamento) -> BloqueioAgenda | None:
        """Só a trava criada por esta tela: férias que cobrem o horário não
        contam, e "liberar" não pode apagar férias."""
        trava: BloqueioAgenda | None = await self.sessao.scalar(
            select(BloqueioAgenda).where(
                BloqueioAgenda.profissional_id == agendamento.profissional_id,
                BloqueioAgenda.inicio_utc == agendamento.inicio_utc,
                BloqueioAgenda.fim_utc == agendamento.fim_utc,
                BloqueioAgenda.motivo == MOTIVO_TRAVA,
            )
        )
        return trava

    async def _reocupado(self, agendamento: Agendamento) -> bool:
        return bool(
            await self.sessao.scalar(
                select(
                    exists().where(
                        Agendamento.profissional_id == agendamento.profissional_id,
                        Agendamento.id != agendamento.id,
                        Agendamento.status.in_(STATUS_OCUPAM_AGENDA),
                        Agendamento.inicio_utc < agendamento.fim_utc,
                        Agendamento.fim_utc > agendamento.inicio_utc,
                    )
                )
            )
        )
