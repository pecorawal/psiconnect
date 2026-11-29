"""Política de cancelamento e falta (decisão de negócio nº 3, ADR 0014).

- **Falta do paciente** consome a sessão.
- **Falta do profissional** devolve a sessão: o paciente não pode pagar pela
  ausência de quem atende.
- **Cancelamento pelo paciente** com pelo menos ``antecedencia`` (2h por padrão,
  ``ParametroSistema``) devolve a sessão; com menos, consome.
- **Cancelamento pelo profissional** sempre devolve.

Função pura: sem banco, sem relógio. Quem chama passa o ``agora``.
"""

from __future__ import annotations

from datetime import datetime, timedelta


def cancelamento_devolve_credito(
    *,
    inicio_utc: datetime,
    agora: datetime,
    antecedencia: timedelta,
    pelo_paciente: bool,
) -> bool:
    if not pelo_paciente:
        return True
    return inicio_utc - agora >= antecedencia
