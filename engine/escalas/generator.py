"""Gerador automático de escalas com OR-Tools CP-SAT.

Uso::

    schedule = generate(start, days, employees, shifts, demands, profile, time_limit_s=20, seed=0)

Perfil legal: ``profile`` pode ser fixo (``LegalProfile``) ou uma função ``data -> perfil`` (ex.:
``legal_profile`` ou ``legal_profile_timeline(collective_agreement=True)``), para escalas que cruzam a
troca de 16/12/2026 (44 h/1 folga -> 42 h/2 folgas) ou 16/12/2027 (40 h). Regras semanais usam o perfil da
segunda-feira da semana; descanso entre jornadas e dias seguidos usam o perfil de cada dia.

Histórico (``history``): a escala do período anterior. Os últimos ``HISTORY_DAYS`` dias antes de
``start`` entram nas contas de dias seguidos, descanso entre jornadas (último turno -> primeiro turno do
período) e horas/folgas da semana que cruza o início do período; com norma coletiva, as folgas do mês já
tiradas também contam. Turno do histórico que não existe em ``shifts`` conta como dia trabalhado sem
horário.

Regras duras (nunca violadas para quem tem escala semanal flexível, como 5x2):
- no máximo 1 turno por pessoa por dia;
- só turnos de ``allowed_shifts`` (vazio = qualquer) e nada nos dias de ``unavailable``;
- descanso mínimo entre jornadas (``rest_between_shifts_min``), contando turnos que cruzam a
  meia-noite e o último turno do histórico;
- no máximo ``max_consecutive_days`` dias de trabalho seguidos, contando o fim do histórico;
- em cada semana (segunda a domingo): horas <= ``weekly_hours`` (somando os dias do histórico) e
  folgas >= ``weekly_rest_days``. Em semanas parciais, os dias que não são conhecidos (fora do período e
  do histórico) contam como folga, então a regra só exige o que é certo. Com ``collective_agreement`` a
  folga semanal vira média mensal: em cada mês civil coberto pelo período, folgas >=
  ``rest_days_needed_in_month`` proporcional ao trecho conhecido do mês (o limite de dias seguidos
  continua valendo);
- teto de dias do estilo por semana (ex.: 5 no 5x2), descontando os dias trabalhados no histórico.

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

Etapas e status: com ``daily_minimums`` a etapa 1 otimiza só a lei dos ciclos fixos e o mínimo diário
(até metade do tempo); o resultado vira teto e dica para a etapa 2, que otimiza o objetivo completo no
tempo restante. Se a soma ponderada dos níveis passar de ``SAFE_OBJECTIVE_BOUND`` (2^53; lojas grandes),
os níveis são quebrados em mais etapas (cada uma fixa o valor achado e passa para a seguinte), em vez de
pesos que estouram o inteiro do CP-SAT. Se uma etapa não achar solução no tempo, fica a solução da etapa
anterior; se nenhuma achar, há uma última tentativa só com lei, mínimo diário e cobertura. A escala nunca
sai vazia por falta de tempo enquanto alguma etapa tiver achado solução.
``Schedule.status`` diz o resultado: "ótima" (todas as etapas provaram o ótimo), "boa" (completa e dentro
das regras, sem prova de ótimo), "parcial" (usada a solução de uma etapa anterior: lei e mínimo diário
tratados, ajustes finos não) ou "sem solução" (nada achado; só os ciclos fixos são preenchidos), e
``Schedule.status_reason`` explica em português, incluindo faltas de mínimo diário/cobertura.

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

from .models import DailyMinimum, Demand, Employee, Schedule, Shift, WorkDay, past_days, workday_shift_id
from .patterns import PATTERNS, cycle_for, works_on
from .rules import LegalProfile, ProfileLike, profile_on, rest_days_needed_in_month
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


SAFE_OBJECTIVE_BOUND = 2 ** 53  # teto do objetivo ponderado: cabe em int64 e é exato em double

STATUS_OPTIMAL, STATUS_GOOD, STATUS_PARTIAL, STATUS_NONE = "ótima", "boa", "parcial", "sem solução"


def _new_solver(limit: float, seed: int) -> cp_model.CpSolver:
    solver = cp_model.CpSolver()
    p = solver.parameters
    p.random_seed = seed
    p.num_workers = 1  # busca de um fio: única forma de ser determinística com limite de tempo
    p.max_deterministic_time = float(limit)
    p.max_time_in_seconds = float(limit) * 3  # trava de segurança
    return solver


def _weighted(levels: list[tuple[str, list, int]]) -> tuple[object, int]:
    """Soma lexicográfica dos níveis (do mais importante para o menos): peso de cada nível = cota
    máxima de todos os níveis abaixo + 1. Devolve (expressão, cota máxima da expressão)."""
    expr, bound, weight = 0, 0, 1
    for _name, terms, b in reversed(levels):
        expr = expr + weight * sum(terms) if terms else expr
        bound = weight * b + bound
        weight = bound + 1
    return expr, bound


def _partition(levels: list[tuple[str, list, int]]) -> list[list[tuple[str, list, int]]]:
    """Agrupa níveis vizinhos enquanto o objetivo ponderado couber em ``SAFE_OBJECTIVE_BOUND``; cada grupo
    vira uma etapa (resolve, fixa o valor como teto, passa para o próximo grupo)."""
    groups: list[list] = []
    cur: list = []
    for lv in levels:
        if cur and _weighted(cur + [lv])[1] > SAFE_OBJECTIVE_BOUND:
            groups.append(cur)
            cur = []
        cur.append(lv)
    if cur:
        groups.append(cur)
    return groups


def generate(
    start: date,
    days: int,
    employees: list[Employee],
    shifts: dict[str, Shift],
    demands: list[Demand],
    profile: ProfileLike,
    time_limit_s: float = 20,
    seed: int = 0,
    allow_overtime: bool = False,
    daily_minimums: list[DailyMinimum] | None = None,
    workdays: dict[str, WorkDay] | None = None,
    weekly_hours: float | None = None,
    workday_options: dict | None = None,
    history: Schedule | None = None,
) -> Schedule:
    """Gera uma escala. Ver o docstring do módulo para regras, prioridades e limitações."""
    if allow_overtime:
        raise NotImplementedError("Hora extra no gerador fica para a próxima versão.")

    if not employees:
        vazia = Schedule(start, days)
        vazia.status = STATUS_NONE
        vazia.status_reason = "Cadastre pelo menos uma pessoa para gerar a escala."
        return vazia

    shifts = dict(shifts or {})
    user_shifts = dict(shifts)
    daily_minimums = list(daily_minimums or [])
    dates = [start + timedelta(days=i) for i in range(days)]

    def prof(d: date) -> LegalProfile:
        p = profile_on(profile, d)
        return replace(p, weekly_hours=weekly_hours) if weekly_hours is not None else p

    def wprof(d: date) -> LegalProfile:  # regras semanais: perfil da segunda-feira da semana
        return prof(d - timedelta(days=d.weekday()))

    if workdays is None:
        flex = employees if not shifts else [e for e in employees if e.has_workday_fields]
        if flex:
            from .workday import resolve_workdays

            # o expediente é o mesmo em todos os dias: usa o perfil mais restrito do período
            wd_profile = min((prof(d) for d in dates), key=lambda p: p.weekly_hours) if dates else prof(start)
            opts = {"daily_minimums": daily_minimums, "seed": seed,
                    "time_limit_s": min(5.0, max(0.2, float(time_limit_s) / 4)), **(workday_options or {})}
            workdays = resolve_workdays(flex, wd_profile, **opts)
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

    shift_ids = sorted(shifts)
    for emp in employees:
        if emp.preferred_shift is not None and emp.preferred_shift not in shifts:
            raise ValueError(f"Turno preferido {emp.preferred_shift!r} de {emp.name} não existe.")
    m = cp_model.CpModel()

    x: dict[tuple[int, int, str], cp_model.IntVar] = {}
    work: dict[tuple[int, int], object] = {}  # IntVar ou 0
    fixed: dict[int, bool] = {}
    allowed_of: dict[int, list[str]] = {}
    past: dict[int, dict[date, Shift | bool | None]] = {}

    for ei, emp in enumerate(employees):
        cycle = cycle_for(emp.pattern, emp.custom_cycle)
        fixed[ei] = cycle is not None
        allowed = [s for s in shift_ids if not emp.allowed_shifts or s in emp.allowed_shifts]
        allowed_of[ei] = allowed
        past[ei] = past_days(history, emp.id, start, user_shifts)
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

    # semanas (segunda a domingo) que intersectam o período: (índices dentro do período, completa?, segunda)
    weeks: list[tuple[list[int], bool, date]] = []
    first_monday = start - timedelta(days=start.weekday())
    wk = first_monday
    while wk < start + timedelta(days=days):
        idx = [(wk + timedelta(days=k) - start).days for k in range(7)]
        inside = [i for i in idx if 0 <= i < days]
        weeks.append((inside, len(inside) == 7, wk))
        wk += timedelta(days=7)

    days_gap: list = []  # dias de trabalho que faltam para fechar a jornada semanal (5x2)
    days_gap_bound = 0
    hard_pen: list[tuple[object, int]] = []  # penalidades "legais" de quem tem ciclo fixo (peso máximo)
    rest_of = [prof(d).rest_between_shifts_min for d in dates]

    def _forbid(ei: int, *lits) -> None:
        """Proíbe que todos os literais valham 1 juntos (penalidade para ciclo fixo)."""
        if fixed[ei]:
            p = m.NewBoolVar("")
            m.Add(sum(lits) - (len(lits) - 1) <= p)
            hard_pen.append((p, 1))
        else:
            m.Add(sum(lits) <= len(lits) - 1)

    for ei, emp in enumerate(employees):
        # descanso entre jornadas (só pares de turnos que a pessoa pode fazer)
        ids = allowed_of[ei]
        for gap_days in (1, 2):
            for s1 in ids:
                for s2 in ids:
                    gap = gap_days * 1440 + shifts[s2].start - _abs_end(shifts[s1])
                    for di in range(days - gap_days):
                        if gap >= rest_of[di + gap_days]:
                            continue
                        a, b = x.get((ei, di, s1)), x.get((ei, di + gap_days, s2))
                        if a is None or b is None:
                            continue
                        _forbid(ei, a, b)
        # descanso entre jornadas com o último turno do período anterior
        for k in (1, 2):
            s1 = past[ei].get(start - timedelta(days=k))
            if not isinstance(s1, Shift):
                continue
            for gap_days in (1, 2):
                di = gap_days - k
                if not 0 <= di < days:
                    continue
                for s2 in ids:
                    v = x.get((ei, di, s2))
                    if v is not None and gap_days * 1440 + shifts[s2].start - _abs_end(s1) < rest_of[di]:
                        _forbid(ei, v)

        # horas semanais (todas as semanas, inclusive parciais, somando o período anterior)
        for idx, _full, monday in weeks:
            wp = wprof(monday)
            cap = int(wp.weekly_hours * 60 + 1e-9)
            before = [past[ei].get(monday + timedelta(days=k)) for k in range(7)
                      if monday + timedelta(days=k) < start]
            hist_min = sum(s.worked_min for s in before if isinstance(s, Shift))
            minutes = sum(shifts[s].worked_min * xv(ei, di, s) for di in idx for s in allowed_of[ei])
            if isinstance(minutes, int):
                continue
            if fixed[ei]:
                top = sum(max(shifts[s].worked_min for s in allowed_of[ei]) for _ in idx) + hist_min
                excess = m.NewIntVar(0, max(0, top - cap), "")
                m.Add(minutes + hist_min - cap <= excess)
                hard_pen.append((excess, max(0, top - cap)))
            else:
                m.Add(minutes <= max(0, cap - hist_min))

        if fixed[ei]:
            continue  # dias de trabalho/folga já estão definidos pelo ciclo

        pat = PATTERNS.get(emp.pattern)
        max_days = pat.max_work_days_week if pat and pat.max_work_days_week else 7
        for idx, full, monday in weeks:
            wp = wprof(monday)
            outside = [monday + timedelta(days=k) for k in range(7)]
            outside = [d for d in outside if d < start]
            hist_work = sum(1 for d in outside if d in past[ei] and past[ei][d] is not None)
            hist_rest = sum(1 for d in outside if d in past[ei] and past[ei][d] is None)
            unknown = 7 - len(idx) - hist_work - hist_rest  # inclui os dias depois do período
            total = sum(work[ei, di] for di in idx)
            m.Add(total <= max(0, min(max_days - hist_work, len(idx))))
            # jornada: quem tem folga de sobra (equipe maior que o mínimo) ainda deve fechar os dias da semana
            avail = sum(1 for di in idx if not isinstance(work[ei, di], int))
            target = min(max_days - hist_work, len(idx)) if full else (len(idx) * max_days) // 7
            target = max(0, min(target, avail))
            if target > 0 and not isinstance(total, int):
                gap = m.NewIntVar(0, target, "")
                m.Add(total + gap >= target)
                days_gap.append(gap)
                days_gap_bound += target
            if not wp.collective_agreement:
                need = wp.weekly_rest_days - hist_rest - unknown
                if need > 0:
                    m.Add(total <= max(0, len(idx) - need))
        di = 0
        while di < days:
            d = dates[di]
            seg = [j for j in range(di, days) if dates[j].month == d.month and dates[j].year == d.year]
            if prof(d).collective_agreement:
                month_len = monthrange(d.year, d.month)[1]
                known = [hd for hd in past[ei] if hd.month == d.month and hd.year == d.year]
                hist_rest = sum(1 for hd in known if past[ei][hd] is None)
                month_need = rest_days_needed_in_month(prof, d.year, d.month)
                need = -(-month_need * (len(seg) + len(known)) // month_len) - hist_rest
                m.Add(sum(work[ei, j] for j in seg) <= max(0, len(seg) - need))
            di = seg[-1] + 1
        # dias seguidos (janela que termina em ``end``, com o limite do dia)
        for end in range(days):
            mx = prof(dates[end]).max_consecutive_days
            if end - mx < 0:
                continue
            m.Add(sum(work[ei, j] for j in range(end - mx, end + 1)) <= mx)
        # dias seguidos que começam no período anterior
        for end in range(days):
            mx = prof(dates[end]).max_consecutive_days
            if end - mx >= 0:
                break
            hist_sum = sum(1 for k in range(1, mx - end + 1)
                           if (start - timedelta(days=k)) in past[ei]
                           and past[ei][start - timedelta(days=k)] is not None)
            if hist_sum:
                m.Add(sum(work[ei, j] for j in range(0, end + 1)) <= max(0, mx - hist_sum))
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
        for idx, full, _monday in weeks:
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

    levels: list[tuple[str, list, int]] = [
        ("lei", [v for v, _ in hard_pen], sum(b for _, b in hard_pen)),
        ("mínimo diário", daily_short, daily_bound),
        ("maior falta diária", [v for v, _ in daily_max], sum(top for _, top in daily_max)),
        ("cobertura", shortfalls, sum(_required(demands, r, s, d) for r in roles for s in shift_ids for d in dates)),
        ("folgas pedidas", req_miss, len(req_miss)),
        ("turno preferido", pref_miss, len(pref_miss)),
        ("dias da jornada", days_gap, days_gap_bound),
        ("justiça", fair, days * len(fair)),
        ("equilíbrio de turnos", [v for v, _ in balance], sum(b for _, b in balance)),
        ("folgas emendadas", comfort, len(comfort)),
    ]

    # Etapas: com mínimo diário, a etapa 1 otimiza só a lei dos ciclos fixos e o mínimo (até metade do
    # tempo). Com o objetivo inteiro de uma vez a busca se perde nos níveis de baixo e não acha o
    # revezamento justo (ex.: 7 pessoas, mínimo 5, 4 semanas). Depois vem o objetivo completo; se a soma
    # ponderada passar de SAFE_OBJECTIVE_BOUND (lojas grandes), ele é quebrado em mais etapas.
    # Cada etapa resolvida vira teto (objetivo <= valor achado) e dica (hint) para a seguinte.
    plan: list[tuple[list, bool]] = []  # (níveis, é etapa de preparo?)
    if daily_short:
        plan += [(g, True) for g in _partition(levels[:3])]
    plan += [(g, False) for g in _partition(levels)]
    hint_vars = list(x.values()) + [w for w in work.values() if not isinstance(w, int)]

    budget = float(time_limit_s)
    remaining = budget
    best: dict[tuple[int, int, str], int] | None = None
    best_values: dict[str, int] = {}
    statuses: list[int] = []
    failed: tuple[int, list] | None = None  # (status, níveis) da etapa que não achou solução
    for k, (group, prep) in enumerate(plan):
        if prep:
            limit = budget / 2 / sum(1 for _, p in plan if p)
        else:
            limit = remaining / sum(1 for _, p in plan[k:] if not p)
        expr, _bound = _weighted(group)
        m.Minimize(expr)
        solver = _new_solver(limit, seed)
        status = solver.Solve(m)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            failed = (status, group)
            break
        statuses.append(status)
        best = {key: solver.Value(v) for key, v in x.items()}
        best_values = {name: solver.Value(sum(terms)) for name, terms, _ in levels if terms}
        used = solver.ResponseProto().deterministic_time
        remaining = max(remaining - used, budget / 2) if prep else max(remaining - used, 0.0)
        if k + 1 < len(plan):
            m.Add(expr <= int(round(solver.ObjectiveValue())))
            m.ClearHints()
            for v in hint_vars:
                m.AddHint(v, solver.Value(v))

    if best is None and failed is not None and failed[0] == cp_model.UNKNOWN:
        # nada achado no tempo: última tentativa só com a lei, o mínimo diário e a cobertura
        expr, _bound = _weighted(levels[:4])
        m.Minimize(expr)
        m.ClearHints()
        solver = _new_solver(max(1.0, budget / 2), seed)
        status = solver.Solve(m)
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            statuses.append(status)
            best = {key: solver.Value(v) for key, v in x.items()}
            best_values = {name: solver.Value(sum(terms)) for name, terms, _ in levels if terms}

    schedule = Schedule(start, days, workdays=dict(workdays))
    for ei, emp in enumerate(employees):
        for di, d in enumerate(dates):
            chosen = None
            if best is not None:
                for s in allowed_of[ei]:
                    if best.get((ei, di, s)):
                        chosen = s
                        break
            elif fixed[ei] and not isinstance(work[ei, di], int):
                # sem solução no tempo: mantém o ciclo com o primeiro turno permitido
                cycle = cycle_for(emp.pattern, emp.custom_cycle)
                if works_on(cycle, emp.cycle_offset, start, d):
                    chosen = allowed_of[ei][0]
            schedule.cells[(emp.id, d)] = chosen

    secs = f"{budget:g} s"
    if best is None:
        schedule.status = STATUS_NONE
        if failed and failed[0] == cp_model.INFEASIBLE:
            schedule.status_reason = (
                "As regras não fecham com estes dados (ex.: escala anterior, ciclos e afastamentos se "
                "contradizem). Confira o histórico e os afastamentos.")
        elif failed and failed[0] == cp_model.MODEL_INVALID:
            schedule.status_reason = "Erro interno ao montar o modelo da escala; avise o suporte."
        else:
            schedule.status_reason = (
                f"Nenhuma escala encontrada em {secs}. Aumente o tempo de geração ou gere por semana. "
                "Só os ciclos fixos (6x2, 12x36...) foram preenchidos.")
    elif failed is not None:
        skipped = [name for name, terms, _ in failed[1] if terms and name not in ("lei", "mínimo diário", "maior falta diária")]
        schedule.status = STATUS_PARTIAL
        schedule.status_reason = (
            f"O tempo ({secs}) acabou antes da etapa final; foi usada a escala da etapa anterior, que respeita "
            "a lei e prioriza o mínimo de pessoas por dia"
            + (f", mas não otimizou: {', '.join(skipped)}" if skipped else "")
            + ". Gere de novo com mais tempo para melhorar.")
    elif all(s == cp_model.OPTIMAL for s in statuses):
        schedule.status = STATUS_OPTIMAL
        schedule.status_reason = "A melhor escala possível com estas regras, equipe e pedidos."
    else:
        schedule.status = STATUS_GOOD
        schedule.status_reason = (
            f"Escala completa e dentro das regras, mas o tempo ({secs}) acabou antes de provar que é a "
            "melhor; gerar com mais tempo pode melhorar justiça e preferências.")
    notes = []
    if best_values.get("lei"):
        notes.append("há escalas de ciclo fixo que passam dos limites legais (veja os alertas)")
    if best_values.get("mínimo diário"):
        notes.append(f"faltam {best_values['mínimo diário']} pessoa(s)-dia para o mínimo diário")
    if best_values.get("cobertura"):
        notes.append(f"faltam {best_values['cobertura']} pessoa(s)-turno na cobertura dos turnos")
    if notes:
        schedule.status_reason += " Atenção: " + "; ".join(notes) + "."
    return schedule
