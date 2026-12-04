"""Validador: confere uma escala e devolve alertas. Nunca bloqueia, só informa.

Expediente flexível: com ``workdays`` (ou ``schedule.workdays``) a pessoa que tem ``WorkDay`` trabalha
nesse expediente em todo dia com célula não vazia; horas, descanso entre jornadas (D04) e os alertas
L01/L02/J02 usam a entrada, o almoço e a saída reais.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .models import DailyMinimum, Demand, Employee, Schedule, Shift, WorkDay, hhmm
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


def _fmt(minutes: int) -> str:
    return f"{minutes // 60}h{minutes % 60:02d}"


def workday_alerts(emp: Employee, wd: WorkDay, profile: LegalProfile, day: date | None = None) -> list[Alert]:
    """Alertas do expediente em si (L01, L02, J02), independentes dos dias da escala."""
    alerts = []
    problems = wd.validate()
    if problems:
        alerts.append(Alert("L02", "violacao", emp.id, day,
            f"O almoço de {emp.name} não cabe no expediente: " + "; ".join(problems) + ".",
            "CLT art. 71"))
    if wd.work_min > 360 and not 60 <= wd.lunch_min <= 120:
        alerts.append(Alert("L01", "depende_de_acordo", emp.id, day,
            f"{emp.name} trabalha {_fmt(wd.work_min)} por dia com {wd.lunch_min} min de almoço; acima de 6 h "
            "a lei pede de 1 h a 2 h. Menos de 1 h (mínimo de 30 min) só com norma coletiva; mais de 2 h só "
            "com acordo escrito ou norma coletiva.",
            "CLT art. 71 e art. 611-A, III"))
    alerts.extend(_j02(emp, wd.work_min, profile, day))
    return alerts


def _j02(emp: Employee, work_min: int, profile: LegalProfile, day: date | None) -> list[Alert]:
    # jornada de 5 dias na carga semanal vigente (42 h = 8h24) é permitida: não alerta
    limit = max(int(round(profile.daily_hours * 60)), int(round(profile.weekly_hours * 60 / 5)))
    if work_min <= limit or profile.collective_agreement:
        return []
    return [Alert("J02", "depende_de_acordo", emp.id, day,
        f"{emp.name} trabalha {_fmt(work_min)} por dia, acima de {_fmt(limit)}. Isso só vale com norma coletiva "
        "(acordo ou convenção de compensação) ou, até 15/12/2027, pela decisão provisória do STF nas "
        "ADIs 8.041 e 8.042.",
        "CLT art. 58 e 59; STF ADIs 8.041 e 8.042")]


def validate(
    schedule: Schedule,
    employees: list[Employee],
    shifts: dict[str, Shift] | None,
    profile: LegalProfile,
    demands: list[Demand] | None = None,
    daily_minimums: list[DailyMinimum] | None = None,
    workdays: dict[str, WorkDay] | None = None,
) -> list[Alert]:
    alerts: list[Alert] = []
    end = schedule.start + timedelta(days=schedule.days - 1)
    in_range = lambda d: schedule.start <= d <= end  # noqa: E731
    shifts = shifts or {}
    workdays = {**schedule.workdays, **(workdays or {})}
    wd_shift = {eid: Shift.from_workday(wd) for eid, wd in workdays.items()}

    def shift_on(emp: Employee, d: date) -> Shift | None:
        cell = schedule.shift_of(emp.id, d)
        if not cell:
            return None
        if emp.id in wd_shift:
            return wd_shift[emp.id]
        return shifts[cell]

    for emp in employees:
        days_worked = [d for i in range(schedule.days)
                       if shift_on(emp, d := schedule.start + timedelta(days=i))]
        first = days_worked[0] if days_worked else None
        # L01, L02, J02: expediente flexível (uma vez por pessoa, no primeiro dia trabalhado)
        if emp.id in workdays:
            alerts.extend(workday_alerts(emp, workdays[emp.id], profile, first))
        else:  # J02 com turnos fixos: uma vez por turno usado
            seen = set()
            for d in days_worked:
                cell = schedule.shift_of(emp.id, d)
                if cell not in seen:
                    seen.add(cell)
                    alerts.extend(_j02(emp, shifts[cell].worked_min, profile, d))
        # J01 e D01: por semana completa dentro da escala
        for week in _weeks(schedule):
            if not all(in_range(d) for d in week):
                continue
            minutes = sum(sh.worked_min for d in week if (sh := shift_on(emp, d)))
            hours = minutes / 60
            rests = sum(1 for d in week if shift_on(emp, d) is None)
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
            s1, s2 = shift_on(emp, d1), shift_on(emp, d2)
            if s1 and s2:
                end1 = s1.start + s1.duration_min  # saída real (pode passar da meia-noite)
                gap = 1440 + s2.start - end1
                if gap < profile.rest_between_shifts_min:
                    alerts.append(Alert("D04", "violacao", emp.id, d2,
                        f"{emp.name} descansa só {_fmt(gap)} entre a saída de {d1:%d/%m} ({hhmm(end1 % 1440)}) e "
                        f"a entrada de {d2:%d/%m} ({hhmm(s2.start)}); o mínimo é "
                        f"{_fmt(profile.rest_between_shifts_min)}.", "CLT art. 66"))
        # C02: escalado quando indisponível
        for d in emp.unavailable:
            if in_range(d) and shift_on(emp, d):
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
            have = sum(1 for e in members if shift_on(e, d))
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
