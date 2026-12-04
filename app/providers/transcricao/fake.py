"""Transcrição falsa: sem modelo, sem rede, determinística.

Devolve uma fala por bloco, com o tamanho do áudio no texto, para o fluxo
inteiro (cifrar, ordenar, buscar, ler) rodar em dev e na suíte.
"""

from __future__ import annotations

from app.providers.base import ResultadoTranscricao, TrechoBruto

#: Bytes por segundo de um opus a ~24 kbit/s: só para inventar uma duração.
BYTES_POR_SEGUNDO = 3000


class FakeTranscriptionProvider:
    nome = "fake"
    modelo = "fake-1"

    async def transcrever(self, audio: bytes, idioma: str = "pt") -> ResultadoTranscricao:
        duracao_ms = max(1, len(audio) * 1000 // BYTES_POR_SEGUNDO)
        if len(audio) < 100:
            return ResultadoTranscricao(trechos=[], duracao_ms=duracao_ms)
        texto = f"fala simulada de {len(audio)} bytes"
        return ResultadoTranscricao(
            trechos=[TrechoBruto(ordem=0, inicio_ms=0, fim_ms=duracao_ms, texto=texto)],
            duracao_ms=duracao_ms,
        )
