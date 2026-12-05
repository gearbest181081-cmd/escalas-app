"""Modelos de dados do motor. Datas são `datetime.date`, horários em minutos desde 00:00."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

# Hora noturna reduzida (CLT art. 73): das 22h às 5h a hora vale 52min30s, então cada minuto de relógio
# noturno conta 60/52,5 = 8/7 de minuto. Para contas exatas em inteiros: tempo computado x 7 =
# 7 x minutos trabalhados + minutos noturnos (o acréscimo é 1/7 do minuto noturno).
NIGHT_START, NIGHT_END = 22 * 60, 5 * 60
NIGHT_HOUR_MIN = 52.5
NIGHT_PREMIUM = 0.20  # adicional noturno urbano (CLT art. 73, caput): 20% sobre a hora diurna


def night_overlap(a: int, b: int) -> int:
    """Minutos de relógio de ``[a, b)`` (minutos desde 00:00 do dia, podendo passar de 1440) dentro de 22h–5h."""
    total = 0
    for base in range(((a // 1440) - 1) * 1440, b + 1, 1440):
        lo, hi = base + NIGHT_START, base + 1440 + NIGHT_END
        total += max(0, min(b, hi) - max(a, lo))
    return total


@dataclass(frozen=True)
class Shift:
    id: str
    name: str
    start: int  # minutos desde 00:00
    end: int  # minutos desde 00:00; se <= start, termina no dia seguinte
    break_min: int = 0
    # início do intervalo (minutos desde 00:00 do dia de entrada; pode passar de 1440). None = não informado:
    # para a hora noturna, o intervalo é suposto fora do período noturno enquanto couber (conta mais noite)
    break_start: int | None = None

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

    @property
    def night_min(self) -> int:
        """Minutos trabalhados (de relógio, sem o intervalo) entre 22h e 5h."""
        end = self.start + self.duration_min
        clock = night_overlap(self.start, end)
        if not clock or not self.break_min:
            return clock
        if self.break_start is None:
            return min(clock, self.worked_min)
        bs = self.break_start if self.break_start >= self.start else self.break_start + 1440
        be = min(bs + self.break_min, end)
        return clock - (night_overlap(bs, be) if be > bs else 0)

    @property
    def computed_x7(self) -> int:
        """7 x minutos computados (hora noturna reduzida): ``7 * worked_min + night_min``."""
        return 7 * self.worked_min + self.night_min

    @classmethod
    def from_workday(cls, workday: "WorkDay", id: str = "expediente", name: str = "Expediente") -> "Shift":
        """Turno equivalente ao expediente (entrada, saída e almoço como intervalo), para o
        validador e o gerador baseados em turnos. ``worked_min`` fica igual a ``workday.work_min``."""
        return cls(id, name, workday.entry, workday.exit % 1440, workday.lunch_min,
                   workday.lunch_start if workday.lunch_min else None)


def daily_work_min(weekly_hours: float, work_days_per_week: int = 5) -> int:
    """Minutos de trabalho por dia para cumprir a jornada semanal em ``work_days_per_week`` dias.

    42 h em 5 dias = 504 min (8h24); 40 h em 5 dias = 480 min (8h); 44 h em 6 dias = 440 min.
    """
    if work_days_per_week <= 0:
        raise ValueError("A semana precisa ter pelo menos 1 dia de trabalho.")
    return int(round(weekly_hours * 60 / work_days_per_week))


def hhmm(minutes: int) -> str:
    """Minutos desde 00:00 em texto HH:MM (passa de 24:00 se cruzar a meia-noite)."""
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


@dataclass(frozen=True)
class WorkDay:
    """Expediente flexível de um dia: entrada, almoço (início e duração livres) e saída calculada.

    Todos os horários em minutos desde 00:00. ``work_min`` são os minutos efetivamente trabalhados
    (sem o almoço). Saída = entrada + ``work_min`` + ``lunch_min``; pode passar de 1440 (dia seguinte).
    ``lunch_min`` 0 = sem almoço.
    """

    entry: int
    lunch_start: int
    lunch_min: int
    work_min: int

    @property
    def exit(self) -> int:
        return self.entry + self.work_min + self.lunch_min

    @property
    def lunch_end(self) -> int:
        return self.lunch_start + self.lunch_min

    @property
    def span_min(self) -> int:
        """Tempo entre a entrada e a saída, com o almoço."""
        return self.work_min + self.lunch_min

    @property
    def work_before_lunch(self) -> int:
        return self.lunch_start - self.entry if self.lunch_min else self.work_min

    @property
    def work_after_lunch(self) -> int:
        return self.work_min - self.work_before_lunch

    @property
    def night_min(self) -> int:
        """Minutos trabalhados (sem o almoço) entre 22h e 5h."""
        if not self.lunch_min:
            return night_overlap(self.entry, self.exit)
        return night_overlap(self.entry, self.lunch_start) + night_overlap(self.lunch_end, self.exit)

    def is_present(self, t: int) -> bool:
        """True se no minuto ``t`` (desde 00:00 do dia) a pessoa está trabalhando (fora do almoço)."""
        if not self.entry <= t < self.exit:
            return False
        return not (self.lunch_min and self.lunch_start <= t < self.lunch_end)

    def validate(self) -> list[str]:
        """Problemas do expediente, em português (lista vazia = coerente)."""
        problems = []
        if not 0 <= self.entry < 1440:
            problems.append(f"a entrada ({self.entry} min) precisa estar entre 00:00 e 23:59")
        if self.work_min <= 0:
            problems.append("o dia precisa ter minutos de trabalho")
        if self.lunch_min < 0:
            problems.append("a duração do almoço não pode ser negativa")
        if self.span_min >= 1440:
            problems.append("o expediente (trabalho + almoço) passa de 24 h")
        if self.lunch_min > 0 and self.work_min > 0:
            if self.lunch_start <= self.entry:
                problems.append(
                    f"o almoço começa às {hhmm(self.lunch_start)}, antes ou na hora da entrada ({hhmm(self.entry)})")
            elif self.lunch_start >= self.entry + self.work_min:
                problems.append(
                    f"o almoço começa às {hhmm(self.lunch_start)}, depois de a pessoa já ter trabalhado o dia "
                    f"inteiro (entrada {hhmm(self.entry)} + {self.work_min} min)")
        return problems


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
    # Expediente flexível (minutos desde 00:00); None = o sistema escolhe (workday.resolve_workdays)
    entry: int | None = None
    lunch_start: int | None = None
    lunch_min: int | None = None

    @property
    def has_workday_fields(self) -> bool:
        return self.entry is not None or self.lunch_start is not None or self.lunch_min is not None


def workday_shift_id(employee_id: str) -> str:
    """Id do turno sintético que representa o expediente de uma pessoa nas células da escala."""
    return f"expediente:{employee_id}"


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


LOCK_WORK, LOCK_OFF = "work", "off"


@dataclass(frozen=True)
class Lock:
    """Trava de uma pessoa num dia, decidida por quem monta a escala; o gerador a trata como regra dura.

    ``kind`` "work" = trabalha nesse dia; "off" = folga nesse dia. Numa trava "work":
    - ``entry``/``lunch_start``/``lunch_min`` (minutos desde 00:00) mudam o expediente SÓ nesse dia (para
      quem trabalha com expediente flexível). Os minutos de trabalho do dia continuam os do expediente-base;
      sem ``lunch_start`` o almoço anda junto com a entrada; o que ficar em branco vem do expediente-base;
    - ``shift_id`` (opcional, para quem trabalha em turnos) fixa o turno do dia.
    """

    employee_id: str
    day: date
    kind: str
    entry: int | None = None
    lunch_start: int | None = None
    lunch_min: int | None = None
    shift_id: str | None = None

    @property
    def has_times(self) -> bool:
        return self.entry is not None or self.lunch_start is not None or self.lunch_min is not None

    def workday(self, base: WorkDay) -> WorkDay:
        """Expediente do dia travado a partir do expediente-base da pessoa."""
        entry = base.entry if self.entry is None else self.entry
        lunch_min = base.lunch_min if self.lunch_min is None else self.lunch_min
        if self.lunch_start is not None:
            lunch_start = self.lunch_start
        else:
            lunch_start = base.lunch_start + (entry - base.entry)
        return WorkDay(entry, lunch_start, lunch_min, base.work_min)


@dataclass
class Schedule:
    start: date
    days: int
    cells: dict[tuple[str, date], str | None] = field(default_factory=dict)  # (employee_id, date) -> shift_id | None (folga)
    overtime_min: dict[tuple[str, date], int] = field(default_factory=dict)
    # expediente de quem trabalha com expediente flexível; nas células dessas pessoas o valor é
    # ``workday_shift_id(employee_id)`` (ou qualquer valor não vazio = trabalha nesse expediente)
    workdays: dict[str, WorkDay] = field(default_factory=dict)
    # expediente diferente só num dia (trava com horário): (employee_id, data) -> WorkDay; vale no lugar
    # de ``workdays[employee_id]`` nesse dia
    day_workdays: dict[tuple[str, date], WorkDay] = field(default_factory=dict)
    # resultado do gerador, para a tela: "ótima" | "boa" | "parcial" | "sem solução" ("" = escala manual)
    status: str = ""
    status_reason: str = ""

    def shift_of(self, employee_id: str, day: date) -> str | None:
        return self.cells.get((employee_id, day))

    def workday_on(self, employee_id: str, day: date) -> WorkDay | None:
        """Expediente da pessoa no dia (o do dia, se houver, senão o expediente-base; None = sem expediente)."""
        return self.day_workdays.get((employee_id, day), self.workdays.get(employee_id))


HISTORY_DAYS = 14  # quantos dias do período anterior são olhados


def past_days(history: Schedule | None, employee_id: str, start: date, shifts: dict[str, Shift] | None,
              lookback: int = HISTORY_DAYS) -> dict[date, Shift | bool | None]:
    """O que a pessoa fez nos ``lookback`` dias antes de ``start``, segundo a escala anterior ``history``.

    Valores: ``None`` = folga; ``Shift`` = trabalhou nesse turno (expediente de ``history.workdays`` ou
    turno de ``shifts``); ``True`` = trabalhou num turno que não existe mais (horário desconhecido).
    Dias fora de ``history`` ficam de fora do dicionário (desconhecidos).
    """
    out: dict[date, Shift | bool | None] = {}
    if history is None:
        return out
    shifts = shifts or {}
    h_end = history.start + timedelta(days=history.days)
    for k in range(1, lookback + 1):
        d = start - timedelta(days=k)
        if not history.start <= d < h_end:
            continue
        cell = history.shift_of(employee_id, d)
        wd = history.workday_on(employee_id, d)
        if not cell:
            out[d] = None
        elif wd is not None:
            out[d] = Shift.from_workday(wd)
        else:
            out[d] = shifts.get(cell, True)
    return out
