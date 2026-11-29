"""Política de cancelamento (ADR 0014)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.services.regras.cancelamento import cancelamento_devolve_credito

AGORA = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
DUAS_HORAS = timedelta(hours=2)


@pytest.mark.parametrize(
    ("faltam", "devolve"),
    [
        (timedelta(days=3), True),
        (timedelta(hours=2), True),  # exatamente no limite ainda vale
        (timedelta(hours=2) - timedelta(seconds=1), False),
        (timedelta(minutes=30), False),
    ],
)
def test_paciente_devolve_so_com_antecedencia(faltam: timedelta, devolve: bool) -> None:
    assert (
        cancelamento_devolve_credito(
            inicio_utc=AGORA + faltam, agora=AGORA, antecedencia=DUAS_HORAS, pelo_paciente=True
        )
        is devolve
    )


def test_profissional_sempre_devolve() -> None:
    assert cancelamento_devolve_credito(
        inicio_utc=AGORA + timedelta(minutes=5),
        agora=AGORA,
        antecedencia=DUAS_HORAS,
        pelo_paciente=False,
    )
