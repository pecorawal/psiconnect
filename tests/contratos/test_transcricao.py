"""Contrato do `TranscriptionProvider`: fake e faster-whisper (modelo simulado).

O faster-whisper de verdade precisa do modelo (~145 MB) e do extra
``transcricao``; aqui o modelo é trocado por um dublê com a mesma interface,
para a suíte rodar no CI sem baixar nada.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest

from app.core.config import Settings, get_settings
from app.providers.base import TranscriptionProvider
from app.providers.transcricao import faster_whisper as fw
from app.providers.transcricao.fake import FakeTranscriptionProvider

pytestmark = pytest.mark.unit

AUDIO = b"\x1aE\xdf\xa3" + b"x" * 6000


def _settings(**extra: Any) -> Settings:
    return get_settings().model_copy(update=extra)


@dataclass
class Segmento:
    start: float
    end: float
    text: str


@dataclass
class Info:
    duration: float


class ModeloDuble:
    def __init__(self) -> None:
        self.chamadas: list[dict[str, Any]] = []

    def transcribe(self, audio: Any, **opcoes: Any) -> tuple[Iterator[Segmento], Info]:
        self.chamadas.append({"bytes": audio.read(), **opcoes})
        segmentos = [
            Segmento(0.0, 2.4, " Olá, tudo bem?"),
            Segmento(2.4, 3.0, "   "),  # silêncio que escapou do VAD
            Segmento(3.0, 5.5, " Hoje quero falar da semana."),
        ]
        return iter(segmentos), Info(duration=6.1)


@pytest.fixture
def duble(monkeypatch: pytest.MonkeyPatch) -> ModeloDuble:
    modelo = ModeloDuble()
    monkeypatch.setattr(fw, "_modelo", modelo)
    return modelo


@pytest.fixture(params=["fake", "faster_whisper"])
def provedor(request: pytest.FixtureRequest, duble: ModeloDuble) -> TranscriptionProvider:
    if request.param == "fake":
        return FakeTranscriptionProvider()
    return fw.FasterWhisperProvider(_settings())


class TestContratoComum:
    async def test_devolve_trechos_com_tempo_e_duracao(
        self, provedor: TranscriptionProvider
    ) -> None:
        resultado = await provedor.transcrever(AUDIO, "pt")
        assert resultado.duracao_ms > 0
        assert resultado.trechos
        for trecho in resultado.trechos:
            assert trecho.texto == trecho.texto.strip() and trecho.texto
            assert 0 <= trecho.inicio_ms <= trecho.fim_ms <= resultado.duracao_ms
        assert provedor.modelo


class TestFasterWhisper:
    async def test_pede_portugues_com_vad_e_em_memoria(self, duble: ModeloDuble) -> None:
        await fw.FasterWhisperProvider(_settings()).transcrever(AUDIO, "pt")
        chamada = duble.chamadas[-1]
        assert chamada["bytes"] == AUDIO  # BytesIO: nada passou pelo disco
        assert chamada["language"] == "pt"
        assert chamada["vad_filter"] is True

    async def test_descarta_segmento_vazio(self, duble: ModeloDuble) -> None:
        resultado = await fw.FasterWhisperProvider(_settings()).transcrever(AUDIO, "pt")
        assert [t.texto for t in resultado.trechos] == [
            "Olá, tudo bem?",
            "Hoje quero falar da semana.",
        ]
        assert resultado.duracao_ms == 6100
        assert resultado.trechos[1].inicio_ms == 3000

    def test_nome_do_modelo_vem_da_configuracao(self) -> None:
        provedor = fw.FasterWhisperProvider(_settings(whisper_modelo="small"))
        assert provedor.modelo == "whisper-small"
