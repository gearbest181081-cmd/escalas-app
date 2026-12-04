"""Estilos de escala. Cada estilo diz ao gerador quais dias a pessoa pode ou deve trabalhar.

Dois tipos:
- ciclo fixo: o padrão de trabalho (T) e folga (F) se repete e a pessoa só escolhe o deslocamento
  (6x2, 12x36, personalizado);
- semanal flexível: o gerador escolhe os dias dentro de limites por semana (5x2).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Pattern:
    key: str
    label: str
    description: str
    cycle: str | None = None  # "T" trabalha, "F" folga; None = semanal flexível
    max_work_days_week: int | None = None  # só para semanal flexível
    default_shift_hours: float = 8


PATTERNS: dict[str, Pattern] = {
    "5x2": Pattern("5x2", "5x2", "5 dias de trabalho e 2 de folga por semana; o programa escolhe as folgas.", None, 5),
    "6x2": Pattern("6x2", "6x2", "6 dias de trabalho seguidos e 2 de folga, em ciclo de 8 dias.", "TTTTTTFF"),
    "12x36": Pattern("12x36", "12x36", "12 horas de trabalho e 36 de descanso, em dias alternados.", "TF", None, 12),
    "custom": Pattern("custom", "Personalizada", "Sequência definida pelo cliente, por exemplo TTTFFTF.", None),
}


def cycle_for(employee_pattern: str, custom_cycle: str | None = None) -> str | None:
    """Ciclo T/F do estilo; None se for semanal flexível. Valida a sequência personalizada."""
    if employee_pattern == "custom":
        if not custom_cycle or set(custom_cycle) - {"T", "F"}:
            raise ValueError("A escala personalizada precisa de uma sequência só com T e F, por exemplo TTTFFTF.")
        return custom_cycle
    return PATTERNS[employee_pattern].cycle


def works_on(cycle: str, offset: int, start: date, day: date) -> bool:
    """True se, no ciclo fixo, a pessoa trabalha em `day` (offset conta a partir de `start`)."""
    index = ((day - start).days + offset) % len(cycle)
    return cycle[index] == "T"
