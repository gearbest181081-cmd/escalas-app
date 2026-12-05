"""Validador: confere uma escala e devolve alertas. Nunca bloqueia, só informa.

Expediente flexível: com ``workdays`` (ou ``schedule.workdays``) a pessoa que tem ``WorkDay`` trabalha
nesse expediente em todo dia com célula não vazia; horas, descanso entre jornadas (D04) e os alertas
L01/L02/L03/J02 usam a entrada, o almoço e a saída reais. Expediente de um dia só (trava com horário):
``day_workdays`` (ou ``schedule.day_workdays``), ``(employee_id, data) -> WorkDay``, vale no lugar do
expediente-base nesse dia (horas, D04 com a saída e a entrada reais de cada dia, e L01/L02/L03/J02 uma vez
por horário diferente).

Perfil legal: ``profile`` pode ser fixo ou uma função ``data -> perfil`` (ex.: ``legal_profile`` ou
``legal_profile_timeline(...)``). Regras semanais (J01, D01) usam o perfil da segunda-feira da semana;
regras do dia (D03, D04, J02) usam o perfil do dia; D02 soma as folgas semanais de cada dia do mês.

Histórico (``history``): a escala do período anterior (os últimos ``HISTORY_DAYS`` dias antes do início
são usados). Com ela, dias seguidos (D03), descanso entre jornadas (D04) e a semana que cruza o começo do
período (J01, D01) são conferidos de verdade. Semanas parciais (começo ou fim do período) também são
conferidas: o alerta sai só quando a falta é certa, contando os dias desconhecidos como folga.

Turno apagado: célula com id de turno que não existe gera T01 (aviso); o dia conta como trabalhado, mas
sem horário (fica fora das horas, do D04 e da jornada diária).

Hora noturna reduzida (CLT art. 73, § 1º): minutos trabalhados entre 22h e 5h contam 8/7 (hora de
52min30s) em J01 e J02 (``Shift.night_min``, ``WorkDay.night_min``). N01 (aviso, só informação): minutos
noturnos e adicional noturno da semana (``night_report``).

Jornada e intervalo (CLT art. 58, 59 e 71): J02 = dia acima de ``daily_hours + overtime_max_per_day``
(10 h), violação (no 12x36, depende de acordo, CLT art. 59-A); a jornada de 8h24 (42 h em 5 dias) não é
alertada. L01 = almoço fora de 1 h–2 h em jornada acima de 6 h (abaixo de 30 min é violação); L03 = menos
de 15 min de intervalo em jornada de mais de 4 h até 6 h. Turnos fixos com ``break_min`` 0 são tratados
como "intervalo não informado" e não geram L01/L03.
"""
from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta

from .models import (NIGHT_PREMIUM, DailyMinimum, Demand, Employee, Schedule, Shift, WorkDay, hhmm,
                     past_days)
from .rules import LegalProfile, ProfileLike, profile_on, rest_days_needed_in_month, week_profile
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


def break_alerts(emp: Employee, work_min: int, break_min: int, day: date | None) -> list[Alert]:
    """L01 (almoço em jornada acima de 6 h) e L03 (intervalo de 15 min entre 4 h e 6 h)."""
    if work_min > 360 and not 60 <= break_min <= 120:
        level = "violacao" if break_min < 30 else "depende_de_acordo"
        return [Alert("L01", level, emp.id, day,
            f"{emp.name} trabalha {_fmt(work_min)} por dia com {break_min} min de almoço; acima de 6 h "
            "a lei pede de 1 h a 2 h. Menos de 1 h (mínimo de 30 min) só com norma coletiva; mais de 2 h só "
            "com acordo escrito ou norma coletiva.",
            "CLT art. 71 e art. 611-A, III")]
    if 240 < work_min <= 360 and break_min < 15:
        return [Alert("L03", "violacao", emp.id, day,
            f"{emp.name} trabalha {_fmt(work_min)} por dia com {break_min} min de intervalo; entre 4 h e 6 h "
            "a lei pede pelo menos 15 min.",
            "CLT art. 71, § 1º")]
    return []


def _computed(minutes_x7: int) -> int:
    """Minutos computados (hora noturna reduzida) a partir de 7 x minutos, arredondados ao minuto."""
    return (minutes_x7 + 3) // 7


def _j02(emp: Employee, work_min: int, profile: LegalProfile, day: date | None, night_min: int = 0) -> list[Alert]:
    """Dia acima do teto diário (jornada normal + horas extras = 10 h). 8h24 com 42 h/semana não alerta.
    Minutos noturnos (22h–5h) contam 8/7 (hora de 52min30s, CLT art. 73, § 1º)."""
    limit = int(round((profile.daily_hours + profile.overtime_max_per_day) * 60))
    if 7 * work_min + night_min <= 7 * limit:
        return []
    shown = _fmt(work_min)
    ref_night = ""
    if night_min:
        shown = (f"{_fmt(work_min)} de relógio ({_fmt(_computed(7 * work_min + night_min))} contando a hora "
                 f"noturna reduzida de {_fmt(night_min)} entre 22h e 5h)")
        ref_night = "; art. 73, § 1º"
    if emp.pattern == "12x36":
        return [Alert("J02", "depende_de_acordo", emp.id, day,
            f"{emp.name} trabalha {shown} no dia, acima de {_fmt(limit)}. Na escala 12x36 isso vale "
            "com acordo individual escrito, convenção ou acordo coletivo.",
            "CLT art. 59-A" + ref_night)]
    return [Alert("J02", "violacao", emp.id, day,
        f"{emp.name} trabalha {shown} no dia; o máximo é {_fmt(limit)} "
        f"({profile.daily_hours:g} h + {profile.overtime_max_per_day:g} h extras).",
        "CLT art. 58 e 59" + ref_night)]


def workday_alerts(emp: Employee, wd: WorkDay, profile: LegalProfile, day: date | None = None) -> list[Alert]:
    """Alertas do expediente em si (L01, L02, L03, J02), independentes dos dias da escala."""
    alerts = []
    problems = wd.validate()
    if problems:
        alerts.append(Alert("L02", "violacao", emp.id, day,
            f"O almoço de {emp.name} não cabe no expediente: " + "; ".join(problems) + ".",
            "CLT art. 71"))
    alerts.extend(break_alerts(emp, wd.work_min, wd.lunch_min, day))
    alerts.extend(_j02(emp, wd.work_min, profile, day, wd.night_min))
    return alerts


@dataclass(frozen=True)
class NightWeek:
    """Trabalho noturno (22h–5h) de uma pessoa numa semana (segunda a domingo), só com os dias da escala.

    ``clock_min``: minutos de relógio no horário noturno; ``computed_min``: os mesmos minutos contados com a
    hora reduzida de 52min30s (x 8/7, arredondado ao minuto); ``premium_min``: o adicional noturno mínimo
    (20% sobre o tempo computado, CLT art. 73) em minutos de hora normal. Informação, não alerta de lei.
    """

    employee_id: str
    week_start: date  # segunda-feira
    clock_min: int
    computed_min: int
    premium_min: int


def night_report(
    schedule: Schedule,
    employees: list[Employee],
    shifts: dict[str, Shift] | None,
    workdays: dict[str, WorkDay] | None = None,
    day_workdays: dict[tuple[str, date], WorkDay] | None = None,
) -> list[NightWeek]:
    """Minutos noturnos e adicional noturno por pessoa e semana (só semanas com trabalho noturno)."""
    shifts = shifts or {}
    workdays = {**schedule.workdays, **(workdays or {})}
    day_wds = {**schedule.day_workdays, **(day_workdays or {})}
    end = schedule.start + timedelta(days=schedule.days)
    out = []
    for emp in employees:
        for week in _weeks(schedule):
            night = 0
            for d in week:
                cell = schedule.shift_of(emp.id, d) if schedule.start <= d < end else None
                if not cell:
                    continue
                wd = day_wds.get((emp.id, d)) or workdays.get(emp.id)
                if wd is not None:
                    night += wd.night_min
                elif cell in shifts:
                    night += shifts[cell].night_min
            if night:
                computed = _computed(8 * night)
                out.append(NightWeek(emp.id, week[0], night, computed, int(round(computed * NIGHT_PREMIUM))))
    return out


def night_alerts(report: list[NightWeek], employees: list[Employee], start: date) -> list[Alert]:
    """N01 (aviso informativo): horas noturnas e adicional noturno da semana. Nunca é violação."""
    names = {e.id: e.name for e in employees}
    return [Alert("N01", "aviso", nw.employee_id, max(nw.week_start, start),
        f"{names.get(nw.employee_id, nw.employee_id)} trabalha {_fmt(nw.clock_min)} de relógio entre 22h e 5h "
        f"na semana de {nw.week_start:%d/%m}, que contam {_fmt(nw.computed_min)} (hora noturna de 52min30s). "
        f"Adicional noturno de pelo menos 20% sobre essas horas (equivale a {_fmt(nw.premium_min)} de hora "
        "normal na folha). Só informação.",
        "CLT art. 73") for nw in report]


def validate(
    schedule: Schedule,
    employees: list[Employee],
    shifts: dict[str, Shift] | None,
    profile: ProfileLike,
    demands: list[Demand] | None = None,
    daily_minimums: list[DailyMinimum] | None = None,
    workdays: dict[str, WorkDay] | None = None,
    history: Schedule | None = None,
    day_workdays: dict[tuple[str, date], WorkDay] | None = None,
) -> list[Alert]:
    alerts: list[Alert] = []
    start = schedule.start
    end = start + timedelta(days=schedule.days - 1)
    in_range = lambda d: start <= d <= end  # noqa: E731
    period = [start + timedelta(days=i) for i in range(schedule.days)]
    shifts = shifts or {}
    workdays = {**schedule.workdays, **(workdays or {})}
    wd_shift = {eid: Shift.from_workday(wd) for eid, wd in workdays.items()}
    day_wds = {**schedule.day_workdays, **(day_workdays or {})}  # expediente só daquele dia (trava com horário)
    prof = lambda d: profile_on(profile, d)  # noqa: E731
    wprof = lambda d: week_profile(profile, d)  # noqa: E731

    for emp in employees:
        past = past_days(history, emp.id, start, shifts)

        def worked(d: date) -> bool:
            if d < start:
                return d in past and past[d] is not None
            return bool(schedule.shift_of(emp.id, d))

        def shift_on(d: date) -> Shift | None:
            """Turno do dia (None = folga ou turno desconhecido)."""
            if d < start:
                s = past.get(d)
                return s if isinstance(s, Shift) else None
            cell = schedule.shift_of(emp.id, d)
            if not cell:
                return None
            if (emp.id, d) in day_wds:
                return Shift.from_workday(day_wds[emp.id, d])
            if emp.id in wd_shift:
                return wd_shift[emp.id]
            return shifts.get(cell)

        days_worked = [d for d in period if worked(d)]
        first = days_worked[0] if days_worked else None
        own_days = {d: wd for (eid, d), wd in day_wds.items() if eid == emp.id and d in days_worked}
        # T01: turno que não existe mais
        missing = {}
        if emp.id not in wd_shift:
            for d in days_worked:
                cell = schedule.shift_of(emp.id, d)
                if d not in own_days and cell not in shifts and cell not in missing:
                    missing[cell] = d
        for cell, d in missing.items():
            alerts.append(Alert("T01", "aviso", emp.id, d,
                f"{emp.name} está escalado no turno {cell!r}, que não existe mais (apagado ou renomeado) a "
                f"partir de {d:%d/%m}. Escolha outro turno; até lá esses dias ficam sem horário nas contas.",
                "Configuração do cliente"))
        # L01, L02, L03, J02 do expediente de um dia só (uma vez por horário diferente do expediente-base)
        seen_wd = {workdays.get(emp.id)}
        for d, wd in sorted(own_days.items()):
            if wd not in seen_wd:
                seen_wd.add(wd)
                alerts.extend(workday_alerts(emp, wd, prof(d), d))
        # L01, L02, L03, J02: expediente flexível (uma vez por pessoa, no primeiro dia trabalhado)
        if emp.id in workdays:
            base_days = [d for d in days_worked if d not in own_days]
            first = base_days[0] if base_days else first
            alerts.extend(workday_alerts(emp, workdays[emp.id], prof(first or start), first))
            seen_ot = set()
            for d in days_worked:  # hora extra lançada na escala
                ot = schedule.overtime_min.get((emp.id, d), 0)
                if ot and ot not in seen_ot:
                    seen_ot.add(ot)
                    alerts.extend(_j02(emp, workdays[emp.id].work_min + ot, prof(d), d, workdays[emp.id].night_min))
        else:  # turnos fixos: uma vez por turno usado (e por valor de hora extra)
            seen = set()
            for d in days_worked:
                if d in own_days:
                    continue
                cell = schedule.shift_of(emp.id, d)
                sh = shifts.get(cell)
                if sh is None:
                    continue
                ot = schedule.overtime_min.get((emp.id, d), 0)
                if (cell, ot) in seen:
                    continue
                if not any(c == cell for c, _ in seen) and sh.break_min > 0:
                    alerts.extend(break_alerts(emp, sh.worked_min, sh.break_min, d))
                seen.add((cell, ot))
                alerts.extend(_j02(emp, sh.worked_min + ot, prof(d), d, sh.night_min))
        # J01 e D01: por semana (parciais também, somando o período anterior; o resto conta como folga)
        for week in _weeks(schedule):
            wp = wprof(week[0])
            known = [d for d in week if in_range(d) or d in past]
            unknown = 7 - len(known)
            day_shifts = [sh for d in known if (sh := shift_on(d))]
            night = sum(sh.night_min for sh in day_shifts)
            # hora noturna reduzida: 7 x minutos computados = 7 x trabalhados + noturnos (exato em inteiros)
            hours = sum(sh.computed_x7 for sh in day_shifts) / 420
            rests = sum(1 for d in known if not worked(d))
            day0 = max(week[0], start)
            partial = " (somando os dias conhecidos desta semana fora da escala)" if unknown or week[0] < start else ""
            if hours > wp.weekly_hours + 1e-9:
                alerts.append(Alert("J01", "violacao", emp.id, day0,
                    f"{emp.name} tem {hours:g} h na semana de {week[0]:%d/%m}{partial}; o limite é "
                    f"{wp.weekly_hours:g} h"
                    + (f" (contando a hora noturna reduzida: {_fmt(night)} de relógio entre 22h e 5h valem "
                       f"{_fmt(_computed(8 * night))})" if night else "")
                    + ".", "EC 141" + ("; CLT art. 73, § 1º" if night else "")))
            if rests + unknown < wp.weekly_rest_days and not wp.collective_agreement:
                alerts.append(Alert("D01", "violacao", emp.id, day0,
                    f"{emp.name} tem {rests} folga(s) na semana de {week[0]:%d/%m}{partial}; a lei pede "
                    f"{wp.weekly_rest_days}.", "EC 141"))
        # D02: folgas no mês com norma coletiva (folga semanal vira média mensal)
        month_starts = sorted({date(d.year, d.month, 1) for d in period})
        for m0 in month_starts:
            if not prof(max(m0, start)).collective_agreement:
                continue
            n = monthrange(m0.year, m0.month)[1]
            month = [m0 + timedelta(days=i) for i in range(n)]
            known = [d for d in month if in_range(d) or d in past]
            rests = sum(1 for d in known if not worked(d))
            unknown = n - len(known)
            need = rest_days_needed_in_month(profile, m0.year, m0.month)
            if rests + unknown < need:
                extra = f" (com {unknown} dia(s) do mês fora da escala contados como folga)" if unknown else ""
                alerts.append(Alert("D02", "violacao", emp.id, max(m0, start),
                    f"{emp.name} tem {rests} folga(s) em {m0:%m/%Y}{extra}; com norma coletiva o mínimo do "
                    f"mês é {need}.", "Portaria MTE 2.041/2026, art. 4º"))
        # D03: dias seguidos (contando o fim do período anterior)
        run = 0
        k = 1
        while worked(start - timedelta(days=k)):
            run += 1
            k += 1
        for d in period:
            run = run + 1 if worked(d) else 0
            mx = prof(d).max_consecutive_days
            if run > mx:
                alerts.append(Alert("D03", "violacao", emp.id, d,
                    f"{emp.name} trabalha mais de {mx} dias seguidos (chega a {run} em {d:%d/%m}).",
                    "EC 141; CLT art. 67"))
                break
        # D04: descanso entre jornadas (inclui a virada do período anterior)
        for d2 in period:
            d1 = d2 - timedelta(days=1)
            s1, s2 = shift_on(d1), shift_on(d2)
            if s1 and s2:
                end1 = s1.start + s1.duration_min  # saída real (pode passar da meia-noite)
                gap = 1440 + s2.start - end1
                rest = prof(d2).rest_between_shifts_min
                if gap < rest:
                    alerts.append(Alert("D04", "violacao", emp.id, d2,
                        f"{emp.name} descansa só {_fmt(gap)} entre a saída de {d1:%d/%m} ({hhmm(end1 % 1440)}) e "
                        f"a entrada de {d2:%d/%m} ({hhmm(s2.start)}); o mínimo é {_fmt(rest)}.", "CLT art. 66"))
        # C02: escalado quando indisponível
        for d in emp.unavailable:
            if in_range(d) and worked(d):
                alerts.append(Alert("C02", "aviso", emp.id, d, f"{emp.name} está escalado em dia de férias ou afastamento.", "Configuração do cliente"))

    # C01: cobertura mínima
    for demand in demands or []:
        for d in period:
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
        for d in period:
            need = required_daily(daily_minimums, key, d)
            have = sum(1 for e in members if schedule.shift_of(e.id, d))
            if have < need:
                alerts.append(Alert("C04", "aviso", None, d,
                    f"{d:%d/%m} tem {have} {who} trabalhando; o mínimo é {need}, faltam {need - have}.",
                    "Configuração do cliente"))
        # demanda semanal média: soma dos mínimos gerais de segunda a domingo (datas avulsas não entram)
        monday = start - timedelta(days=start.weekday())
        general = [m for m in daily_minimums if m.on is None]
        weekly_need = sum(required_daily(general, key, monday + timedelta(days=k)) for k in range(7))
        gap = staffing_gap(members, 0, wprof(end), weekly_need=weekly_need)
        if gap > 0:
            alvo = "a equipe" if key is None else f"o cargo {key}"
            alerts.append(Alert("C05", "aviso", None, None,
                f"Para cumprir o mínimo de pessoas por dia dentro da lei, {alvo} precisa de mais {gap} "
                f"pessoa(s) ({weekly_need} dias de trabalho por semana; a equipe atual cobre menos).",
                "Configuração do cliente"))
    # N01: trabalho noturno e adicional (informação)
    alerts.extend(night_alerts(night_report(schedule, employees, shifts, workdays, day_wds), employees, start))
    return alerts
