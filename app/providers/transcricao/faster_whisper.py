"""Transcrição local com faster-whisper (ADR 0003, ADR 0019).

O áudio chega em bytes e é decodificado em memória (``BytesIO`` → PyAV): nada
vai para o disco. O modelo é carregado uma vez por processo e compartilhado;
a inferência roda numa thread para não travar o event loop, com o número de
threads limitado (``WHISPER_THREADS``) para a VPS não ficar sem CPU para o
resto da plataforma.

Na primeira execução o modelo é baixado do Hugging Face para
``WHISPER_DIR`` (o volume ``whispermodelos`` no container). Isso é o modelo,
não dado de paciente.
"""

from __future__ import annotations

import asyncio
import io
import threading
from typing import Any

from app.core.config import Settings
from app.core.logging import get_logger
from app.providers.base import ResultadoTranscricao, TrechoBruto

log = get_logger(__name__)

_modelo: Any = None
_trava = threading.Lock()


def _carregar(settings: Settings) -> Any:
    """Importa e carrega sob demanda: sem o extra ``transcricao`` instalado, o
    resto da aplicação sobe normalmente."""
    global _modelo
    with _trava:
        if _modelo is None:
            from faster_whisper import WhisperModel

            log.info("whisper.carregando", modelo=settings.whisper_modelo)
            _modelo = WhisperModel(
                settings.whisper_modelo,
                device="cpu",
                compute_type="int8",
                cpu_threads=settings.whisper_threads,
                download_root=str(settings.whisper_dir),
            )
        return _modelo


class FasterWhisperProvider:
    nome = "faster_whisper"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self.modelo = f"whisper-{settings.whisper_modelo}"

    def _transcrever(self, audio: bytes, idioma: str) -> ResultadoTranscricao:
        modelo = _carregar(self._settings)
        segmentos, info = modelo.transcribe(
            io.BytesIO(audio),
            language=idioma,
            # O VAD corta o silêncio antes do modelo: menos CPU e nada de
            # "alucinação" do Whisper em trecho sem fala.
            vad_filter=True,
            beam_size=1,
            condition_on_previous_text=False,
        )
        trechos = [
            TrechoBruto(
                ordem=i,
                inicio_ms=int(seg.start * 1000),
                fim_ms=int(seg.end * 1000),
                texto=seg.text.strip(),
            )
            for i, seg in enumerate(segmentos)
            if seg.text and seg.text.strip()
        ]
        return ResultadoTranscricao(trechos=trechos, duracao_ms=int(info.duration * 1000))

    async def transcrever(self, audio: bytes, idioma: str = "pt") -> ResultadoTranscricao:
        return await asyncio.to_thread(self._transcrever, audio, idioma)
