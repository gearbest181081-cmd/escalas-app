"""Validador: confere uma escala e devolve alertas. Nunca bloqueia, só informa."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .models import DailyMinimum, Demand, Employee, Schedule, Shift
from .rules import LegalProfile
from .staffing import daily_role_keys, required_daily, staffing_gap


@dataclass(frozen=True)
class Alert:
    code: str
    level: str  # "violacao" | "depende_de_acordo" | "aviso"
    employee_id: str | None
    day: date | None
    message: str
    reference: str


def _weeks(schedule: Schedule):
    """Semanas de segunda a domingo que intersectam a escala."""
    first = schedule.start - timedelta(days=schedule.start.weekday())
    last = schedule.start + timedelta(days=schedule.days - 1)
    day = first
    while day <= last:
        yield [day + timedelta(days=i) for i in range(7)]
        day += timedelta(days=7)


def validate(
    schedule: Schedule,
    employees: list[Employee],
    shifts: dict[str, Shift],
    profile: LegalProfile,
    demands: list[Demand] | None = None,
    daily_minimums: list[DailyMinimum] | None = None,
) -> list[Alert]:
    alerts: list[Alert] = []
    end = schedule.start + timedelta(days=schedule.days - 1)
    in_range = lambda d: schedule.start <= d <= end  # noqa: E731

    for emp in employees:
        # J01 e D01: por semana completa dentro da escala
        for week in _weeks(schedule):
            if not all(in_range(d) for d in week):
                continue
            hours = sum(shifts[s].worked_hours for d in week if (s := schedule.shift_of(emp.id, d)))
            rests = sum(1 for d in week if schedule.shift_of(emp.id, d) is None)
            if hours > profile.weekly_hours + 1e-9:
                alerts.append(Alert("J01", "violacao", emp.id, week[0],
                    f"{emp.name} tem {hours:g} h na semana; o limite é {profile.weekly_hours:g} h.", "EC 141"))
            if rests < profile.weekly_rest_days and not profile.collective_agreement:
                alerts.append(Alert("D01", "violacao", emp.id, week[0],
                    f"{emp.name} tem {rests} folga(s) na semana; a lei pede {profile.weekly_rest_days}.", "EC 141"))
        # D03: dias seguidos
        run = 0
        for i in range(schedule.days):
            d = schedule.start + timedelta(days=i)
            run = run + 1 if schedule.shift_of(emp.id, d) else 0
            if run > profile.max_consecutive_days:
                alerts.append(Alert("D03", "violacao", emp.id, d,
                    f"{emp.name} trabalha mais de {profile.max_consecutive_days} dias seguidos.", "EC 141; CLT art. 67"))
                break
        # D04: descanso entre jornadas
        for i in range(schedule.days - 1):
            d1, d2 = schedule.start + timedelta(days=i), schedule.start + timedelta(days=i + 1)
            s1, s2 = schedule.shift_of(emp.id, d1), schedule.shift_of(emp.id, d2)
            if s1 and s2:
                end1 = shifts[s1].end if shifts[s1].end > shifts[s1].start else shifts[s1].end + 1440
                gap = 1440 + shifts[s2].start - end1
                if gap < profile.rest_between_shifts_min:
                    alerts.append(Alert("D04", "violacao", emp.id, d2,
                        f"{emp.name} descansa só {gap // 60}h{gap % 60:02d} entre {d1:%d/%m} e {d2:%d/%m}; o mínimo é 11h.", "CLT art. 66"))
        # C02: escalado quando indisponível
        for d in emp.unavailable:
            if in_range(d) and schedule.shift_of(emp.id, d):
                alerts.append(Alert("C02", "aviso", emp.id, d, f"{emp.name} está escalado em dia de férias ou afastamento.", "Configuração do cliente"))

    # C01: cobertura mínima
    for demand in demands or []:
        for i in range(schedule.days):
            d = schedule.start + timedelta(days=i)
            if demand.on is not None and demand.on != d:
                continue
            if demand.on is None and demand.weekday is not None and demand.weekday != d.weekday():
                continue
            have = sum(1 for e in employees if e.role == demand.role and schedule.shift_of(e.id, d) == demand.shift_id)
            if have < demand.minimum:
                alerts.append(Alert("C01", "aviso", None, d,
                    f"Turno {demand.shift_id} de {d:%d/%m} tem {have} de {demand.minimum} {demand.role}.", "Configuração do cliente"))

    # C04: mínimo de pessoas por dia (qualquer turno); C05: a equipe não basta
    daily_minimums = list(daily_minimums or [])
    for key in daily_role_keys(daily_minimums):
        members = [e for e in employees if key is None or e.role == key]
        who = "pessoa(s)" if key is None else key
        for i in range(schedule.days):
            d = schedule.start + timedelta(days=i)
            need = required_daily(daily_minimums, key, d)
            have = sum(1 for e in members if schedule.shift_of(e.id, d))
            if have < need:
                alerts.append(Alert("C04", "aviso", None, d,
                    f"{d:%d/%m} tem {have} {who} trabalhando; o mínimo é {need}, faltam {need - have}.",
                    "Configuração do cliente"))
        # demanda semanal média: soma dos mínimos gerais de segunda a domingo (datas avulsas não entram)
        monday = schedule.start - timedelta(days=schedule.start.weekday())
        general = [m for m in daily_minimums if m.on is None]
        weekly_need = sum(required_daily(general, key, monday + timedelta(days=k)) for k in range(7))
        gap = staffing_gap(members, 0, profile, weekly_need=weekly_need)
        if gap > 0:
            alvo = "a equipe" if key is None else f"o cargo {key}"
            alerts.append(Alert("C05", "aviso", None, None,
                f"Para cumprir o mínimo de pessoas por dia dentro da lei, {alvo} precisa de mais {gap} "
                f"pessoa(s) ({weekly_need} dias de trabalho por semana; a equipe atual cobre menos).",
                "Configuração do cliente"))
    return alerts
