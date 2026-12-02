"""Entrar, ver o que o perfil pode fazer e sair — o caminho de quem testa à mão."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.seguranca import gerar_hash_senha
from app.core.sessao_web import COOKIE_SESSAO
from app.models import Papel, Usuario
from tests import fabricas as f

pytestmark = [pytest.mark.web, pytest.mark.db]

SENHA = "senha-de-teste-2026"
TEMPLATES = Path(__file__).resolve().parents[2] / "app" / "templates"


def cliente(app: FastAPI) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="http://teste", follow_redirects=False
    )


async def com_senha(sessao: AsyncSession, usuario_id: object) -> Usuario:
    usuario = await sessao.get(Usuario, usuario_id)
    assert usuario is not None
    usuario.senha_hash = gerar_hash_senha(SENHA)
    await sessao.flush()
    return usuario


async def entrar_pela_home(c: AsyncClient, email: str) -> str:
    """Como o navegador: pega o formulário da home e o envia, sem header de HTMX."""
    home = await c.get("/")
    campo = re.search(r'name="csrf_token" value="([^"]+)"', home.text)
    assert campo, "a home precisa ter o formulário de login com o campo CSRF"
    r = await c.post("/entrar", data={"email": email, "senha": SENHA, "csrf_token": campo.group(1)})
    assert r.status_code == 303, r.text
    return r.headers["location"]


class TestFormularioNaHome:
    async def test_quem_nao_entrou_ve_o_login(self, app: FastAPI) -> None:
        async with cliente(app) as c:
            r = await c.get("/")
        assert 'action="/entrar"' in r.text
        assert 'name="email"' in r.text
        assert 'name="senha"' in r.text


class TestFuncionalidadesPorPerfil:
    async def test_paciente(self, app: FastAPI, sessao: AsyncSession) -> None:
        paciente = await f.criar_paciente(sessao)
        usuario = await com_senha(sessao, paciente.usuario_id)
        async with cliente(app) as c:
            assert await entrar_pela_home(c, usuario.email) == "/painel"
            r = await c.get("/painel")
        assert r.status_code == 200
        assert 'href="/paciente/sintomas"' in r.text
        assert 'href="/profissional/agenda"' not in r.text
        assert 'href="/admin/usuarios"' not in r.text

    async def test_profissional(self, app: FastAPI, sessao: AsyncSession) -> None:
        profissional = await f.criar_profissional(sessao)
        usuario = await com_senha(sessao, profissional.usuario_id)
        async with cliente(app) as c:
            assert await entrar_pela_home(c, usuario.email) == "/painel"
            r = await c.get("/painel")
        assert 'href="/profissional/agenda"' in r.text
        assert 'href="/profissional/financeiro"' in r.text
        assert 'href="/paciente/sintomas"' not in r.text

    async def test_admin(self, app: FastAPI, sessao: AsyncSession) -> None:
        admin = await f.criar_usuario(sessao, papel=Papel.ADMIN, nome="Admin Teste")
        usuario = await com_senha(sessao, admin.id)
        async with cliente(app) as c:
            assert await entrar_pela_home(c, usuario.email) == "/painel"
            r = await c.get("/painel")
        assert 'href="/admin/usuarios"' in r.text
        assert 'href="/admin/financeiro/video"' in r.text
        assert "Próximas sessões" not in r.text  # a equipe não atende


class TestSair:
    async def test_botao_sair_do_cabecalho_funciona(
        self, app: FastAPI, sessao: AsyncSession
    ) -> None:
        """O formulário do cabeçalho ia sem o campo CSRF: Sair dava 403 e quem
        entrou não conseguia trocar de usuário."""
        paciente = await f.criar_paciente(sessao)
        usuario = await com_senha(sessao, paciente.usuario_id)
        async with cliente(app) as c:
            await entrar_pela_home(c, usuario.email)
            painel = await c.get("/painel")
            formulario = re.search(
                r'<form method="post" action="/sair".*?</form>', painel.text, re.S
            )
            assert formulario
            campo = re.search(r'name="csrf_token" value="([^"]+)"', formulario.group(0))
            assert campo, "o botão Sair precisa mandar o campo CSRF"

            r = await c.post("/sair", data={"csrf_token": campo.group(1)})
            assert r.status_code == 303
            assert not c.cookies.get(COOKIE_SESSAO)


def test_todo_formulario_post_manda_o_campo_csrf() -> None:
    """Formulário sem HTMX só passa no CSRF com o campo no corpo."""
    sem_campo = []
    for arquivo in TEMPLATES.rglob("*.html"):
        texto = arquivo.read_text(encoding="utf-8")
        for m in re.finditer(r"<form[^>]*method=\"post\"[^>]*>(.*?)</form>", texto, re.S | re.I):
            if "csrf_token" not in m.group(1):
                linha = texto[: m.start()].count("\n") + 1
                sem_campo.append(f"{arquivo.relative_to(TEMPLATES)}:{linha}")
    assert sem_campo == []
