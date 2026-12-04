"""Regras legais versionadas por data (arquivo data/jornada.json)."""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import date, timedelta
from functools import lru_cache
from importlib import resources
from typing import Callable, Union


@dataclass(frozen=True)
class LegalProfile:
    """Limites usados na validação. Vem preenchido com a lei, o cliente pode editar."""

    weekly_hours: float = 42
    weekly_rest_days: int = 2
    daily_hours: float = 8
    overtime_max_per_day: float = 2
    rest_between_shifts_min: int = 660
    max_consecutive_days: int = 6
    divisor: int = 210
    collective_agreement: bool = False


@lru_cache(maxsize=1)
def _load() -> dict:
    with resources.files("escalas").joinpath("data/jornada.json").open(encoding="utf-8") as f:
        return json.load(f)


def legal_profile(on: date) -> LegalProfile:
    """Perfil legal em vigor na data `on` (a troca de 42 h para 40 h é automática)."""
    data = _load()
    stage = None
    for etapa in data["etapas"]:
        if date.fromisoformat(etapa["desde"]) <= on:
            stage = etapa
    if stage is None:
        stage = data["etapas"][0]
    c = data["comuns"]
    return LegalProfile(
        weekly_hours=stage["horas_semanais"],
        weekly_rest_days=stage["folgas_semanais"],
        daily_hours=c["horas_diarias"],
        overtime_max_per_day=c["horas_extras_max_dia"],
        rest_between_shifts_min=c["descanso_entre_jornadas_min"],
        max_consecutive_days=c["max_dias_seguidos"],
        divisor=stage["divisor"],
    )


def min_rest_days_in_month(days_in_month: int) -> int:
    """Folgas mínimas no mês com compensação por norma coletiva (Portaria MTE 2.041/2026, art. 4º)."""
    return -(-2 * days_in_month // 7)


ProfileLike = Union[LegalProfile, Callable[[date], LegalProfile]]
"""Um perfil fixo para o período inteiro, ou uma função ``data -> perfil`` (ex.: ``legal_profile``)."""


def legal_profile_timeline(**overrides) -> Callable[[date], LegalProfile]:
    """Perfil legal que muda com a data (``legal_profile``), com os mesmos ajustes do cliente em todas as
    datas. Ex.: ``legal_profile_timeline(collective_agreement=True)``. Use como ``profile`` no gerador e no
    validador para uma escala que cruza 16/12/2026 ou 16/12/2027."""

    def at(on: date) -> LegalProfile:
        p = legal_profile(on)
        return replace(p, **overrides) if overrides else p

    return at


def profile_on(profile: ProfileLike, on: date) -> LegalProfile:
    """Perfil em vigor na data ``on`` (o próprio perfil, se for fixo)."""
    return profile if isinstance(profile, LegalProfile) else profile(on)


def week_profile(profile: ProfileLike, any_day: date) -> LegalProfile:
    """Perfil das regras semanais (horas e folgas) da semana de segunda a domingo que contém ``any_day``.

    Regra: a semana segue o perfil em vigor na segunda-feira em que começou. Ex.: a semana de 14 a
    20/12/2026 ainda é de 44 h e 1 folga; a partir de 21/12/2026, 42 h e 2 folgas. As regras diárias
    (descanso entre jornadas, dias seguidos, jornada do dia) usam o perfil de cada dia.
    """
    return profile_on(profile, any_day - timedelta(days=any_day.weekday()))


def rest_days_needed_in_month(profile: ProfileLike, year: int, month: int) -> int:
    """Folgas mínimas no mês com norma coletiva: ``ceil(soma das folgas semanais de cada dia / 7)``.

    Com 2 folgas por semana o mês inteiro dá ``min_rest_days_in_month`` (31 dias = 9). Num mês que
    cruza a troca de perfil (dezembro de 2026) a conta é proporcional aos dias de cada perfil.
    """
    from calendar import monthrange

    n = monthrange(year, month)[1]
    total = sum(profile_on(profile, date(year, month, d)).weekly_rest_days for d in range(1, n + 1))
    return -(-total // 7)
