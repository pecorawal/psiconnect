"""Alertas e dashboard só citam métricas que existem.

Renomear uma métrica no código deixaria um painel vazio e um alerta que nunca
dispara — sem erro nenhum. Este teste pega isso.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from app.core import metricas as metricas_app
from app.workers import metricas as metricas_worker

pytestmark = pytest.mark.unit

RAIZ = Path(__file__).resolve().parents[2] / "observabilidade"
SUFIXOS = ("", "_total", "_bucket", "_count", "_sum", "_created")


def _existentes() -> set[str]:
    nomes: set[str] = set()
    for registro in (metricas_app.REGISTRO, metricas_worker.REGISTRO):
        for familia in registro.collect():
            nomes.update(familia.name + sufixo for sufixo in SUFIXOS)
    return nomes


def _citadas(texto: str) -> set[str]:
    return set(re.findall(r"\bpsiconnect_[a-z0-9_]+", texto))


def test_alertas_citam_metricas_existentes() -> None:
    citadas = _citadas((RAIZ / "alertas.yml").read_text(encoding="utf-8"))
    assert citadas, "nenhuma métrica encontrada nos alertas"
    assert citadas - _existentes() == set()


def test_dashboard_cita_metricas_existentes() -> None:
    painel = json.loads(
        (RAIZ / "grafana" / "dashboards" / "psiconnect.json").read_text(encoding="utf-8")
    )
    exprs = " ".join(
        alvo["expr"] for p in painel["panels"] for alvo in p.get("targets", []) if "expr" in alvo
    )
    citadas = _citadas(exprs)
    assert len(citadas) > 10
    assert citadas - _existentes() == set()
