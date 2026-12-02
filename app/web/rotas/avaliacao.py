"""Avaliação de fim de sessão."""

from __future__ import annotations

import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.deps import DbSession, PacienteAtual
from app.core.erros import NaoEncontrado
from app.core.templating import responder
from app.db.sessao import UnitOfWork
from app.models import Agendamento, StatusAgendamento
from app.services.avaliacao_service import AvaliacaoService
from app.web.rotas.auth import destino_seguro

router = APIRouter(prefix="/avaliacao", tags=["avaliacao"])


def montar(templates: Jinja2Templates) -> APIRouter:
    @router.get("/{agendamento_id}", name="avaliacao")
    async def formulario(
        request: Request,
        paciente: PacienteAtual,
        sessao: DbSession,
        agendamento_id: uuid.UUID,
        voltar: str = "",
        antes_de_marcar: bool = False,
    ) -> Response:
        agendamento = await sessao.get(Agendamento, agendamento_id)
        if agendamento is None or agendamento.paciente_id != paciente.usuario_id:
            raise NaoEncontrado("Sessão não encontrada.")
        if agendamento.status is not StatusAgendamento.REALIZADO:
            raise NaoEncontrado("Só é possível avaliar uma sessão já realizada.")

        servico = AvaliacaoService(sessao)
        if await servico.ja_avaliada(agendamento_id):
            # Já avaliada não abre de novo: segue para a próxima, se houver.
            return RedirectResponse(
                await _depois_de_avaliar(servico, paciente.usuario_id, voltar), status_code=303
            )

        pendentes = await servico.pendentes_do_paciente(paciente.usuario_id)
        return responder(
            request,
            templates,
            template_completo="avaliacao/formulario.html",
            contexto={
                "titulo": "Como foi sua sessão?",
                "agendamento": agendamento,
                "pendentes": len(pendentes),
                "antes_de_marcar": antes_de_marcar,
                "voltar": destino_seguro(voltar, ""),
            },
        )

    @router.post("/{agendamento_id}")
    async def responder_avaliacao(
        request: Request,
        paciente: PacienteAtual,
        sessao: DbSession,
        agendamento_id: uuid.UUID,
        nota_plataforma: Annotated[int, Form()],
        nota_profissional: Annotated[int, Form()],
        nota_proprio_cuidado: Annotated[int, Form()],
        comentario_plataforma: Annotated[str, Form()] = "",
        comentario_profissional: Annotated[str, Form()] = "",
        comentario_proprio_cuidado: Annotated[str, Form()] = "",
        voltar: Annotated[str, Form()] = "",
    ) -> Response:
        servico = AvaliacaoService(sessao)
        async with UnitOfWork(sessao):
            await servico.responder(
                paciente_id=paciente.usuario_id,
                agendamento_id=agendamento_id,
                nota_plataforma=nota_plataforma,
                nota_profissional=nota_profissional,
                nota_proprio_cuidado=nota_proprio_cuidado,
                comentario_plataforma=comentario_plataforma,
                comentario_profissional=comentario_profissional,
                comentario_proprio_cuidado=comentario_proprio_cuidado,
            )
        return RedirectResponse(
            await _depois_de_avaliar(servico, paciente.usuario_id, voltar), status_code=303
        )

    return router


async def _depois_de_avaliar(servico: AvaliacaoService, paciente_id: uuid.UUID, voltar: str) -> str:
    """Próxima pendente, se houver; senão, de volta para onde a pessoa ia.

    ``voltar`` é a marcação que foi interrompida pela avaliação; validado como
    caminho do próprio site, para não virar redirecionamento aberto.
    """
    destino = destino_seguro(voltar, "")
    proxima = await servico.pendente_do_paciente(paciente_id)
    if proxima is not None:
        sufixo = f"&voltar={quote(destino, safe='')}" if destino else ""
        return f"/avaliacao/{proxima.id}?seguinte=1{sufixo}"
    return destino or "/painel?avaliada=1"
