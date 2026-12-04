"""Regras legais versionadas por data (arquivo data/jornada.json)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from importlib import resources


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
