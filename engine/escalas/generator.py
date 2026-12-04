"""Gerador automático de escalas com OR-Tools CP-SAT.

Uso::

    schedule = generate(start, days, employees, shifts, demands, profile, time_limit_s=20, seed=0)

Regras duras (nunca violadas para quem tem escala semanal flexível, como 5x2):
- no máximo 1 turno por pessoa por dia;
- só turnos de ``allowed_shifts`` (vazio = qualquer) e nada nos dias de ``unavailable``;
- descanso mínimo entre jornadas (``profile.rest_between_shifts_min``), contando turnos que
  cruzam a meia-noite;
- no máximo ``profile.max_consecutive_days`` dias de trabalho seguidos dentro do período;
- em cada semana completa (segunda a domingo) dentro do período: horas <= ``profile.weekly_hours``
  e folgas >= ``profile.weekly_rest_days``. Com ``profile.collective_agreement`` a folga semanal
  vira média mensal: em cada mês civil coberto pelo período, folgas >= ``min_rest_days_in_month``
  proporcional ao trecho do mês (o limite de dias seguidos continua valendo);
- nas semanas parciais (começo/fim do período) vale só o teto de dias do estilo (ex.: 5 no 5x2)
  e o teto de horas, porque os dias fora do período são desconhecidos.

Estilos de escala (``patterns.py``):
- ciclo fixo (6x2, 12x36, personalizado): os dias de trabalho e folga seguem o ciclo com
  ``cycle_offset`` (``works_on``) e contam como pré-definidos; o solver só escolhe QUAL turno nos
  dias de trabalho. Dia de trabalho em ``unavailable`` (ou sem turno permitido) vira folga.
  Se o ciclo for incompatível com a lei (ex.: 12x36 passa de 42/40 h em semanas com 4 plantões),
  a escala é gerada do mesmo jeito e o validador alerta (J01/D01/D03). Para essas pessoas, horas
  semanais e descanso entre jornadas viram penalidades com peso acima de tudo, para o modelo
  continuar viável.
- semanal flexível (5x2): o solver escolhe os dias, com no máximo ``max_work_days_week`` por semana.

Objetivo (pesos lexicográficos, nesta ordem):
0. mínimo de pessoas por dia (``daily_minimums``, qualquer turno; ``role`` None = todos os cargos):
   primeiro a falta total (pessoas-dia), depois a maior falta num único dia, para que, quando a
   equipe não basta, o déficit fique espalhado (ex.: 6 pessoas 5x2 com mínimo 5 = dias de 4 e de 5,
   nunca de 3). O solver reveza as folgas para cumprir o mínimo todo dia quando é possível;
   quando não é, a lei continua dura e a falta aparece como C04/C05 no validador;
1. falta de cobertura das ``Demand`` (por cargo + turno + dia; uma ``Demand`` com ``on`` sobrepõe as
   de ``weekday``/todos os dias para o mesmo cargo e turno). Se a cobertura for impossível dentro da
   lei, o gerador entrega a melhor escala possível sem relaxar a lei; a falta aparece como C01;
2. folgas pedidas (``requested_off``) não atendidas (só para escalas flexíveis);
2b. turno preferido (``Employee.preferred_shift``): dias trabalhados fora do turno preferido.
   Preferência fora de ``allowed_shifts`` é ignorada; id que não existe em ``shifts`` gera ValueError;
3. justiça: diferença (máx - mín) de domingos, noites e dias de fim de semana trabalhados entre
   pessoas do mesmo cargo;
3b. equilíbrio de turnos diurnos (não noturnos): para quem não tem turno preferido, diferença entre
   o turno mais e o menos usado pela pessoa no período; e, em cada dia, diferença entre o turno mais
   e o menos ocupado (manhã/tarde equilibradas quando nada mais decide);
4. preferir folgas em dias consecutivos e domingo como uma das folgas da semana.

Limitação: sem ``Demand``/``DailyMinimum`` que exija, nada obriga a pessoa a trabalhar todos os dias
do estilo (o gerador não cria dias de trabalho sem necessidade).

Expediente flexível (``WorkDay``, ver ``workday.py``): com ``workdays`` (``employee.id -> WorkDay``) a
pessoa trabalha, em cada dia de trabalho, exatamente aquele expediente. Por dentro ele vira um turno
sintético por pessoa (``Shift.from_workday``, id ``workday_shift_id(employee.id)``), então:
- as horas semanais somam o ``work_min`` real de cada dia (42 h em 5 dias de 504 min = 2520 min, dentro
  do teto; nada de 8 h fixas);
- o descanso entre jornadas usa a saída de um dia e a entrada do outro;
- as células da escala trazem o id sintético e ``Schedule.workdays`` guarda os expedientes.
Com ``workdays`` None, ``resolve_workdays`` é chamado automaticamente: para todas as pessoas quando
``shifts`` está vazio, senão só para quem tem ``entry``/``lunch_start``/``lunch_min`` preenchido (as
outras continuam nos turnos). ``weekly_hours`` sobrescreve ``profile.weekly_hours`` (teto semanal e
minutos por dia); ``workday_options`` vai direto para ``resolve_workdays`` (janelas, almoço, etc.).
Sem expediente flexível, o modelo é exatamente o de antes (mesmas variáveis, na mesma ordem).

Horas extras: esta versão NÃO cria hora extra (``Schedule.overtime_min`` sai vazio).
``allow_overtime=True`` fica para a próxima versão e hoje levanta ``NotImplementedError``.

Com ``daily_minimums`` a resolução tem duas etapas determinísticas: a etapa 1 otimiza só a lei dos
ciclos fixos e o mínimo diário (até metade do tempo); o resultado vira teto e dica para a etapa 2,
que otimiza o objetivo completo no tempo restante.

Determinismo: o solver roda com ``random_seed=seed``, um único fio de busca e limite de tempo
determinístico (``max_deterministic_time = time_limit_s``; na prática perto de 1–1,5 s de relógio
por unidade), então o mesmo seed e as mesmas entradas dão a mesma escala independentemente da
velocidade da máquina. Há uma trava de relógio de 3 × ``time_limit_s``; se uma máquina muito lenta
bater nela, o determinismo deixa de ser garantido. Busca paralela foi descartada porque, com limite
de tempo, ela não é reprodutível (e o modo intercalado gastava ~3× o tempo pela mesma qualidade).
"""
from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta

from ortools.sat.python import cp_model

from dataclasses import replace

from .models import DailyMinimum, Demand, Employee, Schedule, Shift, WorkDay, workday_shift_id
from .patterns import PATTERNS, cycle_for, works_on
from .rules import LegalProfile, min_rest_days_in_month
from .staffing import daily_role_keys, required_daily

NIGHT_START, NIGHT_END = 22 * 60, 5 * 60  # horário noturno (CLT art. 73)


def _night_minutes(shift: Shift) -> int:
    """Minutos do turno dentro de 22h–5h."""
    start, end = shift.start, shift.start + shift.duration_min
    total = 0
    for base in (-1440, 0, 1440):
        lo, hi = base + NIGHT_START, base + 1440 + NIGHT_END
        total += max(0, min(end, hi) - max(start, lo))
    return total


def _is_night(shift: Shift) -> bool:
    return _night_minutes(shift) >= 60


def _abs_end(shift: Shift) -> int:
    return shift.start + shift.duration_min


def _required(demands: list[Demand], role: str, shift_id: str, day: date) -> int:
    specific = [d.minimum for d in demands if d.role == role and d.shift_id == shift_id and d.on == day]
    if specific:
        return max(specific)
    general = [
        d.minimum for d in demands
        if d.role == role and d.shift_id == shift_id and d.on is None
        and (d.weekday is None or d.weekday == day.weekday())
    ]
    return max(general, default=0)


def generate(
    start: date,
    days: int,
    employees: list[Employee],
    shifts: dict[str, Shift],
    demands: list[Demand],
    profile: LegalProfile,
    time_limit_s: float = 20,
    seed: int = 0,
    allow_overtime: bool = False,
    daily_minimums: list[DailyMinimum] | None = None,
    workdays: dict[str, WorkDay] | None = None,
    weekly_hours: float | None = None,
    workday_options: dict | None = None,
) -> Schedule:
    """Gera uma escala. Ver o docstring do módulo para regras, prioridades e limitações."""
    if allow_overtime:
        raise NotImplementedError("Hora extra no gerador fica para a próxima versão.")

    shifts = dict(shifts or {})
    daily_minimums = list(daily_minimums or [])
    if weekly_hours is not None:
        profile = replace(profile, weekly_hours=weekly_hours)
    if workdays is None:
        flex = employees if not shifts else [e for e in employees if e.has_workday_fields]
        if flex:
            from .workday import resolve_workdays

            opts = {"daily_minimums": daily_minimums, "seed": seed,
                    "time_limit_s": min(5.0, max(0.2, float(time_limit_s) / 4)), **(workday_options or {})}
            workdays = resolve_workdays(flex, profile, **opts)
    workdays = {k: v for k, v in (workdays or {}).items() if any(e.id == k for e in employees)}
    synthetic: set[str] = set()
    if workdays:
        plain_ids = tuple(sorted(shifts))
        adapted = []
        for emp in employees:
            wd = workdays.get(emp.id)
            if wd is None:
                adapted.append(emp if emp.allowed_shifts else replace(emp, allowed_shifts=plain_ids))
                continue
            sid = workday_shift_id(emp.id)
            shifts[sid] = Shift.from_workday(wd, sid, f"Expediente de {emp.name}")
            synthetic.add(sid)
            adapted.append(replace(emp, allowed_shifts=(sid,), preferred_shift=None))
        employees = adapted

    dates = [start + timedelta(days=i) for i in range(days)]
    shift_ids = sorted(shifts)
    for emp in employees:
        if emp.preferred_shift is not None and emp.preferred_shift not in shifts:
            raise ValueError(f"Turno preferido {emp.preferred_shift!r} de {emp.name} não existe.")
    m = cp_model.CpModel()

    x: dict[tuple[int, int, str], cp_model.IntVar] = {}
    work: dict[tuple[int, int], object] = {}  # IntVar ou 0
    fixed: dict[int, bool] = {}
    allowed_of: dict[int, list[str]] = {}

    for ei, emp in enumerate(employees):
        cycle = cycle_for(emp.pattern, emp.custom_cycle)
        fixed[ei] = cycle is not None
        allowed = [s for s in shift_ids if not emp.allowed_shifts or s in emp.allowed_shifts]
        allowed_of[ei] = allowed
        for di, d in enumerate(dates):
            if d in emp.unavailable or not allowed:
                work[ei, di] = 0
                continue
            vs = []
            for s in allowed:
                v = m.NewBoolVar(f"x_{ei}_{di}_{s}")
                x[ei, di, s] = v
                vs.append(v)
            w = m.NewBoolVar(f"w_{ei}_{di}")
            m.Add(sum(vs) == w)
            work[ei, di] = w
            if cycle is not None:
                m.Add(w == (1 if works_on(cycle, emp.cycle_offset, start, d) else 0))

    def xv(ei: int, di: int, s: str):
        return x.get((ei, di, s), 0)

    # semanas (segunda a domingo) que intersectam o período, como listas de índices de dias
    weeks: list[tuple[list[int], bool]] = []
    first_monday = start - timedelta(days=start.weekday())
    wk = first_monday
    while wk < start + timedelta(days=days):
        idx = [(wk + timedelta(days=k) - start).days for k in range(7)]
        inside = [i for i in idx if 0 <= i < days]
        weeks.append((inside, len(inside) == 7))
        wk += timedelta(days=7)

    hard_pen = []  # penalidades "legais" de quem tem ciclo fixo (peso máximo)
    weekly_cap = int(profile.weekly_hours * 60 + 1e-9)

    def _bad_pairs(ids: list[str]) -> list[tuple[int, str, str]]:
        """Pares de turnos que violam o descanso entre jornadas (gap em dias: 1 ou 2)."""
        out = []
        for gap_days in (1, 2):
            for s1 in ids:
                for s2 in ids:
                    gap = gap_days * 1440 + shifts[s2].start - _abs_end(shifts[s1])
                    if gap < profile.rest_between_shifts_min:
                        out.append((gap_days, s1, s2))
        return out

    for ei, emp in enumerate(employees):
        # descanso entre jornadas (só pares de turnos que a pessoa pode fazer; mesma ordem de antes)
        for gap_days, s1, s2 in _bad_pairs(allowed_of[ei]):
            for di in range(days - gap_days):
                a, b = x.get((ei, di, s1)), x.get((ei, di + gap_days, s2))
                if a is None or b is None:
                    continue
                if fixed[ei]:
                    p = m.NewBoolVar("")
                    m.Add(a + b - 1 <= p)
                    hard_pen.append(p)
                else:
                    m.Add(a + b <= 1)

        # horas semanais (todas as semanas, inclusive parciais)
        for idx, _full in weeks:
            minutes = sum(shifts[s].worked_min * xv(ei, di, s) for di in idx for s in allowed_of[ei])
            if isinstance(minutes, int):
                continue
            if fixed[ei]:
                excess = m.NewIntVar(0, 7 * 1440, "")
                m.Add(minutes - weekly_cap <= excess)
                hard_pen.append(excess)
            else:
                m.Add(minutes <= weekly_cap)

        if fixed[ei]:
            continue  # dias de trabalho/folga já estão definidos pelo ciclo

        pat = PATTERNS.get(emp.pattern)
        max_days = pat.max_work_days_week if pat and pat.max_work_days_week else 7
        for idx, full in weeks:
            m.Add(sum(work[ei, di] for di in idx) <= min(max_days, len(idx)))
            if full and not profile.collective_agreement:
                m.Add(sum(work[ei, di] for di in idx) <= 7 - profile.weekly_rest_days)
        if profile.collective_agreement:
            di = 0
            while di < days:
                d = dates[di]
                month_len = monthrange(d.year, d.month)[1]
                seg = [j for j in range(di, days) if dates[j].month == d.month and dates[j].year == d.year]
                need = -(-min_rest_days_in_month(month_len) * len(seg) // month_len)
                m.Add(sum(work[ei, j] for j in seg) <= len(seg) - need)
                di = seg[-1] + 1
        # dias seguidos
        win = profile.max_consecutive_days + 1
        for di in range(days - win + 1):
            m.Add(sum(work[ei, j] for j in range(di, di + win)) <= profile.max_consecutive_days)

    # ---- objetivo ----
    # (1) cobertura
    shortfalls = []
    roles = sorted({e.role for e in employees} | {d.role for d in demands})
    for role in roles:
        members = [ei for ei, e in enumerate(employees) if e.role == role]
        for s in shift_ids:
            for di, d in enumerate(dates):
                need = _required(demands, role, s, d)
                if need <= 0:
                    continue
                short = m.NewIntVar(0, need, "")
                m.Add(sum(xv(ei, di, s) for ei in members) + short >= need)
                shortfalls.append(short)

    # (0) mínimo de pessoas por dia, qualquer turno
    daily_short = []
    daily_max = []
    daily_bound = 0
    for key in daily_role_keys(daily_minimums):
        members = [ei for ei, e in enumerate(employees) if key is None or e.role == key]
        needs = [required_daily(daily_minimums, key, d) for d in dates]
        top = max(needs, default=0)
        if top <= 0:
            continue
        worst = m.NewIntVar(0, top, "")
        for di, need in enumerate(needs):
            if need <= 0:
                continue
            short = m.NewIntVar(0, need, "")
            m.Add(sum(work[ei, di] for ei in members) + short >= need)
            m.Add(worst >= short)
            daily_short.append(short)
            daily_bound += need
        daily_max.append((worst, top))

    # (2) folgas pedidas
    req_miss = []
    for ei, emp in enumerate(employees):
        if fixed[ei]:
            continue
        for di, d in enumerate(dates):
            if d in emp.requested_off and not isinstance(work[ei, di], int):
                req_miss.append(work[ei, di])

    # (2b) turno preferido
    pref_miss = []
    for ei, emp in enumerate(employees):
        pref = emp.preferred_shift
        if pref is None or pref not in allowed_of[ei]:
            continue
        for di in range(days):
            if isinstance(work[ei, di], int):
                continue
            miss = m.NewBoolVar("")
            m.Add(miss == work[ei, di] - x[ei, di, pref])
            pref_miss.append(miss)

    # (3) justiça por cargo
    night_ids = [s for s in shift_ids if _is_night(shifts[s])]
    fair = []
    for role in roles:
        members = [ei for ei, e in enumerate(employees) if e.role == role]
        if len(members) < 2:
            continue
        metrics = {
            "dom": lambda ei: sum(work[ei, di] for di, d in enumerate(dates) if d.weekday() == 6),
            "fds": lambda ei: sum(work[ei, di] for di, d in enumerate(dates) if d.weekday() >= 5),
            "noite": lambda ei: sum(xv(ei, di, s) for di in range(days) for s in night_ids),
        }
        for name, fn in metrics.items():
            if name == "noite" and not night_ids:
                continue
            hi = m.NewIntVar(0, days, "")
            lo = m.NewIntVar(0, days, "")
            for ei in members:
                expr = fn(ei)
                m.Add(hi >= expr)
                m.Add(lo <= expr)
            spread = m.NewIntVar(0, days, "")
            m.Add(spread == hi - lo)
            fair.append(spread)

    # (4) folgas emendadas e domingo de folga (só escalas flexíveis)
    comfort = []
    for ei in range(len(employees)):
        if fixed[ei]:
            continue
        for di in range(1, days - 1):
            w0, w1, w2 = work[ei, di - 1], work[ei, di], work[ei, di + 1]
            if isinstance(w1, int):
                continue
            iso = m.NewBoolVar("")  # folga isolada: trabalha antes e depois
            m.Add(w0 + w2 - w1 - 1 <= iso)
            comfort.append(iso)
        for idx, full in weeks:
            sundays = [di for di in idx if dates[di].weekday() == 6]
            if full and sundays and not isinstance(work[ei, sundays[0]], int):
                comfort.append(work[ei, sundays[0]])

    # (3b) equilíbrio de turnos diurnos: por pessoa sem preferência e por dia
    balance = []
    day_ids = [s for s in shift_ids if not _is_night(shifts[s]) and s not in synthetic]

    def _spread(exprs: list, bound: int) -> None:
        hi = m.NewIntVar(0, bound, "")
        lo = m.NewIntVar(0, bound, "")
        for e in exprs:
            m.Add(hi >= e)
            m.Add(lo <= e)
        spread = m.NewIntVar(0, bound, "")
        m.Add(spread == hi - lo)
        balance.append((spread, bound))

    for ei, emp in enumerate(employees):
        own = [s for s in day_ids if s in allowed_of[ei]]
        if emp.preferred_shift is None and len(own) >= 2:
            _spread([sum(xv(ei, di, s) for di in range(days)) for s in own], days)
    used = [s for s in day_ids if any(s in allowed_of[ei] for ei in range(len(employees)))]
    if len(used) >= 2:
        for di in range(days):
            counts = [sum(xv(ei, di, s) for ei in range(len(employees))) for s in used]
            if all(isinstance(c, int) for c in counts):
                continue
            _spread(counts, len(employees))

    b4 = len(comfort)
    w35 = b4 + 1
    b35 = w35 * sum(b for _, b in balance) + b4
    w3 = b35 + 1
    b3 = w3 * days * len(fair) + b35
    w25 = b3 + 1
    b25 = w25 * len(pref_miss) + b3
    w2 = b25 + 1
    b2 = w2 * len(req_miss) + b25
    w1 = b2 + 1
    b1 = w1 * sum(_required(demands, r, s, d) for r in roles for s in shift_ids for d in dates) + b2
    wm = b1 + 1  # maior falta diária
    bm = wm * sum(top for _, top in daily_max) + b1
    wd = bm + 1  # falta diária total
    bd = wd * daily_bound + bm
    w0 = bd + 1
    full_objective = (
        w0 * sum(hard_pen) + wd * sum(daily_short) + wm * sum(v for v, _ in daily_max)
        + w1 * sum(shortfalls) + w2 * sum(req_miss) + w25 * sum(pref_miss)
        + w3 * sum(fair) + w35 * sum(v for v, _ in balance) + sum(comfort)
    )

    def _solver(limit: float) -> cp_model.CpSolver:
        solver = cp_model.CpSolver()
        p = solver.parameters
        p.random_seed = seed
        p.num_workers = 1  # busca de um fio: única forma de ser determinística com limite de tempo
        p.max_deterministic_time = float(limit)
        p.max_time_in_seconds = float(limit) * 3  # trava de segurança
        return solver

    budget = float(time_limit_s)
    if daily_short:
        # Etapa 1: só a lei (ciclos fixos) e o mínimo diário. Com o objetivo inteiro de uma vez a
        # busca se perde nos níveis de baixo e não acha o revezamento justo (ex.: 7 pessoas, mínimo
        # 5, 4 semanas). O valor achado vira teto na etapa 2 e a solução vira dica (hint) completa.
        km = sum(top for _, top in daily_max) + 1
        kd = km * (sum(top for _, top in daily_max) + 1)
        k0 = kd * (daily_bound + 1)
        stage1 = k0 * sum(hard_pen) + kd * sum(daily_short) + km * sum(v for v, _ in daily_max)
        m.Minimize(stage1)
        solver1 = _solver(budget / 2)
        status1 = solver1.Solve(m)
        if status1 in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            m.Add(stage1 <= int(round(solver1.ObjectiveValue())))
            for v in list(x.values()) + [w for w in work.values() if not isinstance(w, int)]:
                m.AddHint(v, solver1.Value(v))
            budget = max(budget - solver1.ResponseProto().deterministic_time, budget / 2)
    m.Minimize(full_objective)
    solver = _solver(budget)
    status = solver.Solve(m)

    schedule = Schedule(start, days, workdays=dict(workdays))
    ok = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    for ei, emp in enumerate(employees):
        for di, d in enumerate(dates):
            chosen = None
            if ok:
                for s in allowed_of[ei]:
                    v = x.get((ei, di, s))
                    if v is not None and solver.Value(v):
                        chosen = s
                        break
            elif fixed[ei] and not isinstance(work[ei, di], int):
                # sem solução no tempo: mantém o ciclo com o primeiro turno permitido
                cycle = cycle_for(emp.pattern, emp.custom_cycle)
                if works_on(cycle, emp.cycle_offset, start, d):
                    chosen = allowed_of[ei][0]
            schedule.cells[(emp.id, d)] = chosen
    return schedule
