"""Expediente flexível: entrada, almoço e saída calculada, por pessoa.

``resolve_workdays`` devolve o ``WorkDay`` efetivo de cada pessoa:

- minutos de trabalho por dia = ``day_min`` ou ``weekly_hours / work_days_per_week`` (42 h em 5 dias =
  504 min; 40 h = 480 min). ``weekly_hours`` None = ``profile.weekly_hours`` (a empresa pode escolher
  40 h antes de 2027 passando ``weekly_hours=40``);
- o que a pessoa já tem definido (``Employee.entry``, ``lunch_start``, ``lunch_min``) é respeitado como
  está, mesmo fora das janelas ou fora da grade (o validador alerta se não fizer sentido);
- o que está em branco o sistema escolhe com CP-SAT:
  * entrada na grade de ``grid`` min (padrão 30), com o expediente inteiro (entrada até saída) dentro
    da janela de funcionamento ``open_start``–``open_end`` (padrão 07:00–20:00);
  * almoço automático com ``default_lunch_min`` (padrão 90, limitado a 60–120 min), começando na grade
    e inteiro dentro de ``lunch_window`` (padrão 10:00–15:00), com pelo menos 1 h de trabalho antes e
    depois e, quando possível, nenhum trecho de trabalho seguido acima de 6 h;
  * se nada disso couber (ex.: entrada fixada às 14:00), as exigências são relaxadas em etapas
    (primeiro o limite de 6 h por trecho, depois a janela do almoço).

Objetivo (lexicográfico), medido em amostras no meio de cada fatia de 15 min da janela de funcionamento
(presença = trabalhando e fora do almoço):

0. ``lunch_min_present``: em toda amostra de ``lunch_window``, pelo menos esse número de pessoas
   presentes entre as que trabalham no dia. Com ``daily_minimums`` (mínimo geral, ``role`` None) o número
   de pessoas que trabalham num dia pode ser só esse mínimo ``k`` (as outras de folga); como não se sabe
   quem folga, exige-se o pior caso: presentes >= ``lunch_min_present + (n - k)``. Restrição macia de peso
   máximo: se for impossível, entrega-se o melhor possível;
1. maior número mínimo de presentes na janela; 2. menor pico;
3. uniformidade: soma dos quadrados dos presentes por amostra (com o total de trabalho fixo, é mínima
   quando a curva é plana);
4. desempate: almoço perto do meio da jornada (trechos antes e depois parecidos).

Determinismo: 1 fio, ``random_seed=seed``, limite de tempo determinístico ``time_limit_s``.

Limitações: todas as pessoas passadas entram na mesma curva de presença (chame por cargo para
equilibrar cada cargo separadamente); o expediente é o mesmo em todos os dias de trabalho; a duração do
almoço automático é fixa (``default_lunch_min``), o solver só escolhe o horário.
"""
from __future__ import annotations

from ortools.sat.python import cp_model

from .models import DailyMinimum, Employee, WorkDay, daily_work_min
from .rules import LegalProfile

SAMPLE_MIN = 15


def _grid(lo: int, hi: int, step: int) -> list[int]:
    return list(range(lo, hi + 1, step)) if hi >= lo else []


def _workers_per_day(daily_minimums: list[DailyMinimum] | None, n: int) -> int:
    general = [d.minimum for d in daily_minimums or [] if d.role is None and d.on is None and d.minimum > 0]
    return min(min(general, default=n), n)


def _candidates(emp: Employee, work_min: int, *, open_start: int, open_end: int, lunch_window: tuple[int, int],
                lunch_min: int, grid: int) -> list[WorkDay]:
    """Expedientes possíveis da pessoa, do mais exigente para o mais relaxado (primeira etapa não vazia)."""
    dur = emp.lunch_min if emp.lunch_min is not None else lunch_min
    if emp.entry is not None:
        entries = [emp.entry]
    else:
        entries = _grid(open_start, open_end - work_min - dur, grid) or [open_start]
    if emp.lunch_start is not None:
        lunch_starts = [emp.lunch_start]
    elif dur == 0:
        lunch_starts = [0]
    else:
        lunch_starts = _grid(lunch_window[0], lunch_window[1] - dur, grid)
    if emp.entry is not None and emp.lunch_start is not None:
        return [WorkDay(emp.entry, emp.lunch_start, dur, work_min)]

    def make(entry_list, lunch_list):
        return [WorkDay(e, ls, dur, work_min) for e in entry_list for ls in lunch_list]

    auto_lunch = emp.lunch_start is None and dur > 0
    combos = make(entries, lunch_starts)
    sane = [w for w in combos if not w.validate()
            and (not auto_lunch or (w.work_before_lunch >= 60 and w.work_after_lunch >= 60))]
    strict = [w for w in sane if not auto_lunch or (w.work_before_lunch <= 360 and w.work_after_lunch <= 360)]
    if strict:
        return strict
    if sane:
        return sane
    if auto_lunch:  # janela do almoço impossível (ex.: entrada fixada tarde): almoço em qualquer ponto da grade
        wide = []
        for e in entries:
            first = e + 60 + (-(e + 60 - lunch_window[0]) % grid)
            wide += [WorkDay(e, ls, dur, work_min) for ls in _grid(first, e + work_min - 60, grid)]
        wide_strict = [w for w in wide if w.work_before_lunch <= 360 and w.work_after_lunch <= 360]
        if wide_strict or wide:
            return wide_strict or wide
    # último recurso: entrada definida/primeira da janela e almoço no meio da jornada
    e = entries[0]
    ls = lunch_starts[0] if emp.lunch_start is not None else e + work_min // 2
    return [WorkDay(e, ls, dur, work_min)]


def resolve_workdays(
    employees: list[Employee],
    profile: LegalProfile,
    weekly_hours: float | None = None,
    work_days_per_week: int = 5,
    day_min: int | None = None,
    *,
    open_start: int = 7 * 60,
    open_end: int = 20 * 60,
    lunch_window: tuple[int, int] = (10 * 60, 15 * 60),
    default_lunch_min: int = 90,
    grid: int = 30,
    daily_minimums: list[DailyMinimum] | None = None,
    lunch_min_present: int | None = None,
    time_limit_s: float = 5,
    seed: int = 0,
) -> dict[str, WorkDay]:
    """Expediente efetivo de cada pessoa (``employee.id -> WorkDay``). Ver o docstring do módulo."""
    if not employees:
        return {}
    hours = profile.weekly_hours if weekly_hours is None else weekly_hours
    work_min = day_min if day_min is not None else daily_work_min(hours, work_days_per_week)
    lunch_min = max(60, min(120, default_lunch_min))
    cands = [
        _candidates(e, work_min, open_start=open_start, open_end=open_end, lunch_window=lunch_window,
                    lunch_min=lunch_min, grid=grid)
        for e in employees
    ]
    if all(len(c) == 1 for c in cands):
        return {e.id: c[0] for e, c in zip(employees, cands)}

    n = len(employees)
    samples = [t + SAMPLE_MIN // 2 for t in range(open_start, open_end, SAMPLE_MIN)]
    m = cp_model.CpModel()
    choice: list[list[tuple[WorkDay, object]]] = []
    for ei, cs in enumerate(cands):
        if len(cs) == 1:
            choice.append([(cs[0], 1)])
            continue
        vs = [(w, m.NewBoolVar(f"c_{ei}_{k}")) for k, w in enumerate(cs)]
        m.AddExactlyOne(v for _, v in vs)
        choice.append(vs)

    present = []
    for t in samples:
        expr = sum(v for opts in choice for w, v in opts if w.is_present(t))
        p = m.NewIntVar(0, n, f"p_{t}")
        m.Add(p == expr)
        present.append((t, p))

    lo = m.NewIntVar(0, n, "lo")
    hi = m.NewIntVar(0, n, "hi")
    squares = []
    for _, p in present:
        m.Add(lo <= p)
        m.Add(hi >= p)
        sq = m.NewIntVar(0, n * n, "")
        m.AddMultiplicationEquality(sq, [p, p])
        squares.append(sq)

    short = []
    short_bound = 0
    if lunch_min_present is not None and lunch_min_present > 0:
        need = min(n, lunch_min_present + (n - _workers_per_day(daily_minimums, n)))
        for t, p in present:
            if lunch_window[0] <= t < lunch_window[1]:
                s = m.NewIntVar(0, need, "")
                m.Add(p + s >= need)
                short.append(s)
                short_bound += need

    tie = []
    tie_bound = 0
    for opts in choice:
        if len(opts) == 1:
            continue
        worst = max(abs(w.work_before_lunch - w.work_after_lunch) for w, _ in opts) // grid
        tie_bound += worst
        tie.extend((abs(w.work_before_lunch - w.work_after_lunch) // grid) * v for w, v in opts)

    w4 = 1
    w3 = tie_bound + 1
    w2 = w3 * (len(squares) * n * n + 1)
    w1 = w2 * (n + 1)
    w0 = w1 * (n + 1)
    m.Minimize(w0 * sum(short) + w1 * (n - lo) + w2 * hi + w3 * sum(squares) + w4 * sum(tie))

    solver = cp_model.CpSolver()
    prm = solver.parameters
    prm.random_seed = seed
    prm.num_workers = 1
    prm.max_deterministic_time = float(time_limit_s)
    prm.max_time_in_seconds = float(time_limit_s) * 3
    status = solver.Solve(m)
    ok = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)

    result = {}
    for emp, opts in zip(employees, choice):
        chosen = opts[0][0]
        if ok:
            for w, v in opts:
                if isinstance(v, int) or solver.Value(v):
                    chosen = w
                    break
        result[emp.id] = chosen
    return result


def presence(workdays: dict[str, WorkDay] | list[WorkDay], t: int) -> int:
    """Pessoas trabalhando (fora do almoço) no minuto ``t``."""
    items = workdays.values() if isinstance(workdays, dict) else workdays
    return sum(1 for w in items if w.is_present(t))


def presence_curve(workdays: dict[str, WorkDay] | list[WorkDay], start: int, end: int, step: int = 1) -> list[int]:
    """Presentes a cada ``step`` minutos em ``[start, end)``."""
    return [presence(workdays, t) for t in range(start, end, step)]
