"""Provedor de vídeo falso.

O ponto: **o fluxo de lobby e admissão é real** — só o WebRTC é falso. A sala
simulada é uma página servida pela própria aplicação, com cronômetro e botões,
de modo que a Fase 1 inteira pode ser demonstrada sem conta no daily.co.

Isso tira o provedor de vídeo do caminho crítico: se a conta demorar a ser
liberada, o walking skeleton fecha assim mesmo.
"""

from __future__ import annotations

import secrets
from datetime import datetime

from app.core.config import Settings
from app.core.tempo import agora_utc
from app.providers.base import Participante, Sala
from app.services.regras.uso_video import minutos_cobrados


class FakeVideoProvider:
    nome = "fake"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._salas: dict[str, Sala] = {}
        #: Quem já foi admitido pelo profissional, por sala.
        self._admitidos: dict[str, set[str]] = {}
        #: Primeira entrada de cada participante (o token emitido marca a
        #: entrada) e o uso consolidado quando a sala é encerrada.
        self._entradas: dict[str, dict[str, datetime]] = {}
        self._uso: dict[str, int] = {}

    async def criar_sala(self, nome: str, expira_em: datetime, *, privada: bool = True) -> Sala:
        sala = Sala(
            nome=nome,
            # Precisa bater com a rota real: o iframe da sala aponta para cá,
            # e um caminho errado só aparece como quadro em branco.
            url=f"{self._settings.app_base_url}/sessao/simulada/{nome}",
            expira_em=expira_em,
            provedor_sala_id=f"fake-sala-{secrets.token_hex(6)}",
        )
        self._salas[nome] = sala
        self._admitidos.setdefault(nome, set())
        return sala

    async def emitir_token(self, sala: str, participante: Participante, expira_em: datetime) -> str:
        self._entradas.setdefault(sala, {}).setdefault(participante.id, agora_utc())
        # Formato opaco, como o real: nada de informação útil embutida.
        return f"faketoken.{sala}.{participante.id}.{secrets.token_urlsafe(16)}"

    async def admitir(self, sala: str, participante_id: str) -> None:
        self._admitidos.setdefault(sala, set()).add(participante_id)

    def foi_admitido(self, sala: str, participante_id: str) -> bool:
        return participante_id in self._admitidos.get(sala, set())

    async def encerrar_sala(self, nome: str) -> None:
        entradas = self._entradas.pop(nome, {})
        if entradas:
            fim = agora_utc()
            self._uso[nome] = sum(minutos_cobrados(e, fim) or 0 for e in entradas.values())
        self._salas.pop(nome, None)
        self._admitidos.pop(nome, None)

    async def participante_minutos(self, sala: str) -> int | None:
        """Como o real: só há número depois que alguém usou a sala e ela fechou.

        O fake vive na memória do processo; o worker, outro processo, recebe
        ``None`` e a sessão fica com a estimativa — o mesmo caminho de quando o
        provedor real não tem o dado.
        """
        return self._uso.get(sala)

    def url_de_entrada(self, sala_url: str, token: str) -> str:
        separador = "&" if "?" in sala_url else "?"
        return f"{sala_url}{separador}token={token}"
