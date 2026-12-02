"""O stream do lobby testado direto, sem HTTP nem banco.

Pela pilha ASGI inteira (httpx -> middlewares -> StreamingResponse) estes
testes penduravam no CI com cobertura ligada (E5), sem que o produto tivesse
problema. A lógica do protocolo vive em ``transmitir_estado`` e é testada aqui;
autorização e status HTTP continuam em ``tests/web/test_sessao_lobby.py``.
"""

from __future__ import annotations

import pytest

from app.core.sse import KEEPALIVE
from app.models import Sessao
from app.services.sessao_service import EstadoLobby
from app.web.rotas import sessao as rotas_sessao
from app.web.rotas.sessao import transmitir_estado

pytestmark = pytest.mark.unit


def estado(
    *, pode_entrar: bool = False, mensagem: str = "Aguardando o profissional"
) -> EstadoLobby:
    return EstadoLobby(
        sessao=Sessao(),
        profissional_presente=pode_entrar,
        paciente_admitido=pode_entrar,
        pode_entrar=pode_entrar,
        mensagem=mensagem,
    )


class Cliente:
    """Faz o papel da rota: devolve estados em sequência e conta as chamadas."""

    def __init__(self, *estados: EstadoLobby, desconecta_apos: int | None = None) -> None:
        self.estados = list(estados)
        self.leituras = 0
        self.liberacoes = 0
        self.desconecta_apos = desconecta_apos

    async def ler_estado(self) -> EstadoLobby:
        self.leituras += 1
        if self.estados:
            return self.estados.pop(0)
        return estado()

    async def liberar_conexao(self) -> None:
        self.liberacoes += 1

    async def desconectou(self) -> bool:
        return self.desconecta_apos is not None and self.liberacoes > self.desconecta_apos


async def consumir(inicial: EstadoLobby, cliente: Cliente) -> str:
    partes = [
        parte
        async for parte in transmitir_estado(
            inicial,
            renderizar=lambda e: f"<p>{e.mensagem}</p>",
            ler_estado=cliente.ler_estado,
            liberar_conexao=cliente.liberar_conexao,
            desconectou=cliente.desconectou,
            url_sala="/sessao/1/sala",
            rotulo="1",
        )
    ]
    return "".join(partes)


@pytest.fixture(autouse=True)
def _stream_curto(monkeypatch: pytest.MonkeyPatch) -> None:
    """Em produção: ciclo de 2s, stream de 15min. Aqui, tudo em milissegundos."""
    monkeypatch.setattr(rotas_sessao, "INTERVALO_SSE_S", 0.01)
    monkeypatch.setattr(rotas_sessao, "DURACAO_MAXIMA_STREAM_S", 0.2)


class TestTransmitirEstado:
    async def test_primeiro_evento_traz_o_estado_de_espera(self) -> None:
        recebido = await consumir(estado(), Cliente())
        assert recebido.startswith("event: estado\n")
        assert "retry: " in recebido  # o cliente aprende quando reconectar
        assert "Aguardando o profissional" in recebido
        assert "event: entrar" not in recebido

    async def test_manda_entrar_quando_ja_liberado(self) -> None:
        cliente = Cliente()
        recebido = await consumir(estado(pode_entrar=True, mensagem="Pode entrar"), cliente)
        assert "event: entrar\ndata: /sessao/1/sala\n\n" in recebido
        assert cliente.leituras == 0  # nem chega a esperar

    async def test_manda_entrar_quando_o_profissional_admite(self) -> None:
        cliente = Cliente(estado(), estado(pode_entrar=True, mensagem="Pode entrar"))
        recebido = await consumir(estado(), cliente)
        assert recebido.count("event: estado") == 2
        assert recebido.endswith("event: entrar\ndata: /sessao/1/sala\n\n")

    async def test_o_estado_so_e_reenviado_quando_muda(self) -> None:
        """Reenviar o mesmo HTML a cada ciclo desperdiçaria banda e faria a tela piscar."""
        cliente = Cliente()
        recebido = await consumir(estado(), cliente)
        assert cliente.leituras > 3  # vários ciclos rodaram...
        assert recebido.count("event: estado") == 1  # ...e um único evento saiu

    async def test_manda_keepalive_no_silencio(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Sem tráfego nenhum, um proxy no caminho derruba a conexão ociosa."""
        monkeypatch.setattr(rotas_sessao, "INTERVALO_KEEPALIVE_S", 0.03)
        recebido = await consumir(estado(), Cliente())
        assert KEEPALIVE in recebido

    async def test_sem_keepalive_quando_ha_pouco_silencio(self) -> None:
        recebido = await consumir(estado(), Cliente())
        assert KEEPALIVE not in recebido

    async def test_devolve_a_conexao_antes_de_cada_espera(self) -> None:
        cliente = Cliente()
        await consumir(estado(), cliente)
        # Toda leitura nova vem depois de devolver a conexão ao pool.
        assert cliente.liberacoes == cliente.leituras > 0

    async def test_para_quando_o_cliente_desconecta(self) -> None:
        cliente = Cliente(desconecta_apos=1)
        await consumir(estado(), cliente)
        assert cliente.leituras == 1

    async def test_erro_no_meio_encerra_o_stream_sem_propagar(self) -> None:
        async def quebra() -> EstadoLobby:
            raise RuntimeError("banco caiu")

        cliente = Cliente()
        cliente.ler_estado = quebra  # type: ignore[method-assign]
        recebido = await consumir(estado(), cliente)
        assert recebido.count("event: estado") == 1
