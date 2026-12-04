"""Modelos de dados do motor. Datas são `datetime.date`, horários em minutos desde 00:00."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class Shift:
    id: str
    name: str
    start: int  # minutos desde 00:00
    end: int  # minutos desde 00:00; se <= start, termina no dia seguinte
    break_min: int = 0

    @property
    def duration_min(self) -> int:
        end = self.end if self.end > self.start else self.end + 1440
        return end - self.start

    @property
    def worked_min(self) -> int:
        return self.duration_min - self.break_min

    @property
    def worked_hours(self) -> float:
        return self.worked_min / 60


@dataclass
class Employee:
    id: str
    name: str
    role: str
    pattern: str = "5x2"  # chave de patterns.PATTERNS
    cycle_offset: int = 0  # deslocamento no ciclo, para padrões de ciclo fixo
    allowed_shifts: tuple[str, ...] = ()  # vazio = qualquer turno
    unavailable: frozenset[date] = frozenset()  # férias, afastamento
    requested_off: frozenset[date] = frozenset()  # folgas pedidas (preferência)
    custom_cycle: str | None = None  # ex.: "TTTFFTF" para pattern == "custom"
    preferred_shift: str | None = None  # id do turno preferido; None = o gerador decide


@dataclass(frozen=True)
class Demand:
    """Pessoas necessárias de um cargo em um turno. `weekday` 0=segunda ... 6=domingo; `on` sobrepõe uma data."""

    shift_id: str
    role: str
    minimum: int
    weekday: int | None = None
    on: date | None = None


@dataclass(frozen=True)
class DailyMinimum:
    """Pessoas mínimas trabalhando no dia, em qualquer turno.

    `role` None = conta todos os cargos; `weekday` 0=segunda ... 6=domingo (None = todos os dias);
    `on` sobrepõe uma data específica (para o mesmo `role`).
    """

    minimum: int
    role: str | None = None
    weekday: int | None = None
    on: date | None = None


@dataclass
class Schedule:
    start: date
    days: int
    cells: dict[tuple[str, date], str | None] = field(default_factory=dict)  # (employee_id, date) -> shift_id | None (folga)
    overtime_min: dict[tuple[str, date], int] = field(default_factory=dict)

    def shift_of(self, employee_id: str, day: date) -> str | None:
        return self.cells.get((employee_id, day))
