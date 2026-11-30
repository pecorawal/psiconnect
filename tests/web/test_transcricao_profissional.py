"""Consentimento do profissional para a transcrição (ADR 0015)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models import AceiteTermo, TermoVersionado, TipoTermo
from tests import fabricas as f
from tests.web.test_sessao_lobby import cenario, cliente, logar

pytestmark = [pytest.mark.web, pytest.mark.db]


async def aceites_da_sessao(sessao: AsyncSession, sessao_id: object) -> list[TipoTermo]:
    return list(
        (
            await sessao.execute(
                select(TermoVersionado.tipo)
                .join(AceiteTermo, AceiteTermo.termo_id == TermoVersionado.id)
                .where(AceiteTermo.sessao_id == sessao_id)
            )
        )
        .scalars()
        .all()
    )


class TestPortaDoProfissional:
    async def test_profissional_ve_o_proprio_termo(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        profissional, _, agendamento, _ = await cenario(sessao)
        async with cliente(app) as c:
            await logar(c, sessao, settings, profissional.usuario_id)
            r = await c.get(f"/sessao/{agendamento.id}")

        assert r.status_code == 200
        assert "Transcrição desta sessão" in r.text
        # O texto do termo vai na íntegra: é ele que o hash do aceite prova.
        assert "não constitui prontuário" in r.text
        assert "sessão acontece normalmente, sem transcrição" in r.text

    async def test_entrar_sem_consentir_e_permitido_e_nao_transcreve(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        profissional, _, agendamento, atendimento = await cenario(sessao)
        async with cliente(app) as c:
            headers = await logar(c, sessao, settings, profissional.usuario_id)
            r = await c.post(f"/sessao/{agendamento.id}/consentir", data={}, headers=headers)

        assert r.status_code == 303
        assert r.headers["location"] == f"/sessao/{agendamento.id}/lobby"
        await sessao.refresh(atendimento)
        assert atendimento.transcricao_consentida_profissional is False
        assert atendimento.transcricao_ativa is False
        assert TipoTermo.CONSENT_TRANSCRICAO_PROFISSIONAL not in await aceites_da_sessao(
            sessao, atendimento.id
        )

    async def test_consentir_grava_o_aceite_desta_sessao(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        profissional, _, agendamento, atendimento = await cenario(sessao)
        async with cliente(app) as c:
            headers = await logar(c, sessao, settings, profissional.usuario_id)
            r = await c.post(
                f"/sessao/{agendamento.id}/consentir", data={"ciente": "1"}, headers=headers
            )
            assert r.status_code == 303

            # Já decidido: a porta de entrada não pergunta de novo.
            r = await c.get(f"/sessao/{agendamento.id}")
            assert r.status_code == 303
            assert r.headers["location"] == f"/sessao/{agendamento.id}/lobby"

        await sessao.refresh(atendimento)
        assert atendimento.transcricao_consentida_profissional is True
        assert await aceites_da_sessao(sessao, atendimento.id) == [
            TipoTermo.CONSENT_TRANSCRICAO_PROFISSIONAL
        ]

    async def test_profissional_de_outra_sessao_recebe_404(
        self, app: FastAPI, sessao: AsyncSession, settings: Settings
    ) -> None:
        _, _, agendamento, atendimento = await cenario(sessao)
        outro = await f.criar_profissional(sessao, nome="Outro Profissional")
        async with cliente(app) as c:
            headers = await logar(c, sessao, settings, outro.usuario_id)
            r = await c.post(
                f"/sessao/{agendamento.id}/consentir", data={"ciente": "1"}, headers=headers
            )
        assert r.status_code == 404
        await sessao.refresh(atendimento)
        assert atendimento.transcricao_consentida_profissional is False


class TestTranscricaoSoComOsDois:
    @pytest.mark.parametrize(
        ("paciente", "profissional", "ativa"),
        [(True, True, True), (True, False, False), (False, True, False), (False, False, False)],
    )
    async def test_exige_os_dois_consentimentos(
        self, sessao: AsyncSession, paciente: bool, profissional: bool, ativa: bool
    ) -> None:
        _, _, _, atendimento = await cenario(sessao)
        atendimento.transcricao_consentida_paciente = paciente
        atendimento.transcricao_consentida_profissional = profissional
        assert atendimento.transcricao_ativa is ativa

    @pytest.mark.parametrize(
        ("profissional_consentiu", "selo"),
        [(True, "Transcrição ativa"), (False, "Sem transcrição")],
    )
    async def test_sala_mostra_ao_paciente_se_ha_transcricao(
        self,
        app: FastAPI,
        sessao: AsyncSession,
        settings: Settings,
        profissional_consentiu: bool,
        selo: str,
    ) -> None:
        """O paciente consentiu esperando transcrição: precisa ver que não há."""
        from app.core.tempo import agora_utc

        _, paciente, agendamento, atendimento = await cenario(sessao)
        atendimento.transcricao_consentida_profissional = profissional_consentiu
        atendimento.paciente_admitido_em = agora_utc()
        await sessao.flush()

        async with cliente(app) as c:
            await logar(c, sessao, settings, paciente.usuario_id)
            r = await c.get(f"/sessao/{agendamento.id}/sala")

        assert r.status_code == 200
        assert selo in r.text
