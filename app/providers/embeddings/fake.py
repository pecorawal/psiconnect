"""Embeddings falsos, mas úteis: textos com palavras em comum ficam próximos.

Cada palavra cai numa posição do vetor por hash; o vetor é normalizado. Não é
semântica de verdade, mas basta para a busca por similaridade da suíte ter
resultado previsível — e tem a dimensão da coluna (1536, ADR 0017).
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence

from app.models.transcricao import DIMENSAO_EMBEDDING


class FakeEmbeddingProvider:
    nome = "fake"

    @property
    def dimensao(self) -> int:
        return DIMENSAO_EMBEDDING

    async def gerar(self, textos: Sequence[str]) -> Sequence[Sequence[float]]:
        return [self._um(t) for t in textos]

    def _um(self, texto: str) -> list[float]:
        vetor = [0.0] * DIMENSAO_EMBEDDING
        for palavra in re.findall(r"\w+", texto.lower()):
            indice = int(hashlib.sha256(palavra.encode()).hexdigest(), 16) % DIMENSAO_EMBEDDING
            vetor[indice] += 1.0
        norma = math.sqrt(sum(x * x for x in vetor)) or 1.0
        return [x / norma for x in vetor]
