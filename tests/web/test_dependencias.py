"""Invariantes sobre o conjunto de rotas: dependências async e destinos que existem."""

from __future__ import annotations

import inspect
from collections.abc import Iterator
from typing import Any

from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute


def _rotas(rotas: list[Any]) -> Iterator[APIRoute]:
    """As rotas de verdade: ``app.routes`` traz os routers incluídos embrulhados."""
    for rota in rotas:
        if isinstance(rota, APIRoute):
            yield rota
        elif (original := getattr(rota, "original_router", None)) is not None:
            yield from _rotas(original.routes)


def _dependencias(dependant: Dependant) -> Iterator[Dependant]:
    for sub in dependant.dependencies:
        yield sub
        yield from _dependencias(sub)


def test_toda_dependencia_e_async(app: FastAPI) -> None:
    """Dependência ``def`` vai para o pool de threads do anyio a cada requisição.

    Além do custo inútil, era uma das causas dos testes de SSE pendurados (E5): uma
    thread herdada de um laço de eventos já fechado nunca devolvia o resultado.
    Geradores assíncronos (``get_db``) também contam como async.
    """
    sincronas = sorted(
        {
            f"{rota.path} -> {dep.call.__module__}.{dep.call.__qualname__}"
            for rota in _rotas(app.routes)
            for dep in _dependencias(rota.dependant)
            if dep.call is not None
            and not (inspect.iscoroutinefunction(dep.call) or inspect.isasyncgenfunction(dep.call))
        }
    )
    assert sum(1 for _ in _rotas(app.routes)) > 50  # o percurso achou as rotas
    assert sincronas == []


def test_destino_depois_do_login_existe_para_todo_papel(app: FastAPI) -> None:
    """O admin era mandado para ``/admin``, que não existe: entrava e via 404."""
    from app.web.rotas.auth import DESTINO_POR_PAPEL

    paginas = {rota.path for rota in _rotas(app.routes) if "GET" in (rota.methods or set())}
    assert {papel: destino in paginas for papel, destino in DESTINO_POR_PAPEL.items()} == {
        papel: True for papel in DESTINO_POR_PAPEL
    }
