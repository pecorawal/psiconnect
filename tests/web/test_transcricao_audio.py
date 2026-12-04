"""Rotas da transcrição: envio do bloco de áudio e leitura do texto."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.tempo import agora_utc
from app.models import Papel, StatusSessao
from tests import fabricas as f
from tests.web.test_sessao_lobby import cenario, cliente, logar

pytestmark = [pytest.mark.web, pytest.mark.db]

AUDIO = b"\x1aE\xdf\xa3" + b"x" * 6000


async def em_andamento(sessao: AsyncSession):  # type: ignore[no-untyped-def]
    profissional, paciente, agendamento, atendimento = await cenario(sessao)
    atendimento.status = StatusSessao.EM_ANDAMENTO
    atendimento.iniciada_em = agora_utc() - timedelta(minutes=5)
    atendimento.profissional_entrou_em = atendimento.iniciada_em
    atendimento.paciente_admitido_em = atendimento.iniciada_em
    await sessao.flush()
    return profissional, paciente, agendamento, atendimento


class TestEnvioDoAudio:
    async def test_participante_envia_e_a_fala_aparece_para_os_dois(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        profissional, paciente, agendamento, _ = await em_andamento(sessao)
        async with cliente(app) as c:
            headers = await logar(c, sessao, settings, paciente.usuario_id)
            r = await c.post(
                f"/sessao/{agendamento.id}/audio",
                content=AUDIO,
                headers={**headers, "Content-Type": "audio/webm"},
            )
            assert r.status_code == 200, r.text
            assert r.json() == {"falas": 1}
            pagina = await c.get(f"/sessao/{agendamento.id}/transcricao")
        assert pagina.status_code == 200
        assert "fala simulada" in pagina.text
        assert "Paciente" in pagina.text

        async with cliente(app) as c:
            await logar(c, sessao, settings, profissional.usuario_id)
            pagina = await c.get(f"/sessao/{agendamento.id}/transcricao")
        assert "fala simulada" in pagina.text

    async def test_sem_csrf_e_recusado(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        _, paciente, agendamento, _ = await em_andamento(sessao)
        async with cliente(app) as c:
            await logar(c, sessao, settings, paciente.usuario_id)
            r = await c.post(f"/sessao/{agendamento.id}/audio", content=AUDIO)
        assert r.status_code == 403

    async def test_estranho_e_admin_recebem_404(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        """Admin não lê transcrição (ADR 0003); quem não é da sessão nem sabe que existe."""
        _, _, agendamento, _ = await em_andamento(sessao)
        intruso = await f.criar_paciente(sessao, nome="Outra Pessoa")
        admin = await f.criar_usuario(sessao, papel=Papel.ADMIN, nome="Admin Teste")
        for usuario_id in (intruso.usuario_id, admin.id):
            async with cliente(app) as c:
                headers = await logar(c, sessao, settings, usuario_id)
                envio = await c.post(
                    f"/sessao/{agendamento.id}/audio", content=AUDIO, headers=headers
                )
                leitura = await c.get(f"/sessao/{agendamento.id}/transcricao")
            assert envio.status_code == 404
            assert leitura.status_code == 404

    async def test_corpo_grande_demais_nem_e_lido(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        _, paciente, agendamento, _ = await em_andamento(sessao)
        async with cliente(app) as c:
            headers = await logar(c, sessao, settings, paciente.usuario_id)
            r = await c.post(
                f"/sessao/{agendamento.id}/audio", content=b"x" * 1_000_001, headers=headers
            )
        assert r.status_code == 413


class TestSala:
    async def test_sala_carrega_a_captura_quando_a_transcricao_esta_ativa(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        profissional, _, agendamento, _ = await em_andamento(sessao)
        async with cliente(app) as c:
            await logar(c, sessao, settings, profissional.usuario_id)
            r = await c.get(f"/sessao/{agendamento.id}/sala")
        assert r.status_code == 200
        assert "js/transcricao.js" in r.text
        assert f'data-url="/sessao/{agendamento.id}/audio"' in r.text
