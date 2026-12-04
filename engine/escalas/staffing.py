"""Dimensionamento de equipe: quantas pessoas são precisas para ter um mínimo por dia.

Capacidade semanal de uma pessoa (dias de trabalho por semana, em média), conforme o estilo:

- semanal flexível (5x2): ``min(max_work_days_week, 7 - weekly_rest_days, floor(weekly_hours / shift_hours))``.
  O piso vem de os dias de cada semana serem inteiros (5x2 com 42 h e turnos de 8 h = 5 dias).
- ciclo fixo (6x2, 12x36, personalizado): ``7 * dias_T / tamanho_do_ciclo`` (6x2 = 6/8 * 7 = 5,25;
  12x36 = 7/2 = 3,5), limitado por ``weekly_hours / shift_hours`` sem piso, porque a média é fracionária.
  Com ciclos e deslocamentos bem distribuídos, a conta média é também a conta dia a dia: no 6x2 cada
  uma das 8 posições do ciclo precisa de ``minimum`` pessoas e cada pessoa cobre 6 delas, logo
  ``n * 6 >= 8 * minimum``, o mesmo que ``n * 5,25 >= 7 * minimum``.

Pessoas necessárias = ``ceil(7 * minimum / capacidade)``, calculado com frações exatas
(``fractions.Fraction``) para não errar o arredondamento (ex.: 5x2, mínimo 5 = 35/5 = 7 exatos, e não 8).

Limitações: não considera férias/afastamentos, nem turnos de durações diferentes na mesma pessoa,
nem norma coletiva (folga como média mensal).
"""
from __future__ import annotations

from collections import Counter
from datetime import date
from fractions import Fraction
from math import ceil, floor

from .models import DailyMinimum, Employee
from .patterns import PATTERNS, cycle_for
from .rules import LegalProfile


def weekly_capacity(pattern_key: str, profile: LegalProfile, shift_hours: float | None = None,
                    custom_cycle: str | None = None) -> Fraction:
    """Dias de trabalho por semana (média) que uma pessoa do estilo pode dar dentro da lei.

    `shift_hours` None = duração padrão do estilo (8 h; 12 h no 12x36).
    """
    pattern = PATTERNS[pattern_key]
    hours = Fraction(str(shift_hours if shift_hours is not None else pattern.default_shift_hours))
    by_hours = Fraction(str(profile.weekly_hours)) / hours
    cycle = cycle_for(pattern_key, custom_cycle)
    if cycle is None:
        flex = pattern.max_work_days_week if pattern.max_work_days_week else 7
        return Fraction(min(flex, 7 - profile.weekly_rest_days, floor(by_hours)))
    return min(Fraction(7 * cycle.count("T"), len(cycle)), by_hours)


def people_needed(minimum: int, pattern_key: str, profile: LegalProfile, shift_hours: float = 8) -> int:
    """Menor número de pessoas do estilo para ter `minimum` trabalhando todos os dias.

    5x2: ceil(7 * minimum / 5); 6x2: ceil(7 * minimum / 5,25) = ceil(4 * minimum / 3);
    12x36: ceil(7 * minimum / 3,5) = 2 * minimum. Ver o docstring do módulo.
    """
    if minimum <= 0:
        return 0
    cap = weekly_capacity(pattern_key, profile, shift_hours)
    if cap <= 0:
        raise ValueError(f"O estilo {pattern_key} não permite nenhum dia de trabalho com esse perfil legal.")
    return ceil(Fraction(7 * minimum) / cap)


def staffing_gap(employees: list[Employee], minimum: int, profile: LegalProfile, *,
                 weekly_need: int | None = None) -> int:
    """Quantas pessoas faltam na equipe (>= 0) para ter `minimum` pessoas por dia.

    Soma a capacidade semanal (dias de trabalho) de cada pessoa conforme o estilo dela e compara com
    ``7 * minimum`` (ou `weekly_need`, em pessoas-dia por semana, quando o mínimo varia por dia da
    semana). A falta em pessoas-dia é convertida em pessoas pela capacidade do estilo mais comum da
    equipe (5x2 se a equipe estiver vazia), arredondando para cima.
    """
    need = Fraction(weekly_need if weekly_need is not None else 7 * minimum)
    have = sum((weekly_capacity(e.pattern, profile, custom_cycle=e.custom_cycle) for e in employees), Fraction(0))
    deficit = need - have
    if deficit <= 0:
        return 0
    if employees:
        key = Counter(e.pattern for e in employees if e.pattern != "custom").most_common(1)
        ref_key = key[0][0] if key else "5x2"
    else:
        ref_key = "5x2"
    ref = weekly_capacity(ref_key, profile)
    if ref <= 0:
        ref = weekly_capacity("5x2", profile)
    return ceil(deficit / ref)


def required_daily(daily_minimums: list[DailyMinimum], role: str | None, day: date) -> int:
    """Mínimo de pessoas em `day` para a chave de cargo `role` (None = todos os cargos).

    Um `DailyMinimum` com `on` igual ao dia sobrepõe os gerais; entre os gerais vale o maior
    que se aplica (todos os dias ou o mesmo dia da semana).
    """
    specific = [d.minimum for d in daily_minimums if d.role == role and d.on == day]
    if specific:
        return max(specific)
    general = [
        d.minimum for d in daily_minimums
        if d.role == role and d.on is None and (d.weekday is None or d.weekday == day.weekday())
    ]
    return max(general, default=0)


def daily_role_keys(daily_minimums: list[DailyMinimum]) -> list[str | None]:
    """Chaves de cargo presentes, com None (todos os cargos) primeiro."""
    keys = {d.role for d in daily_minimums}
    return ([None] if None in keys else []) + sorted(k for k in keys if k is not None)
