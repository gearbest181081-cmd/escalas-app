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
- em cada semana (segunda a domingo): horas <= ``weekly_hours`` (somando os dias do histórico; entre 22h
  e 5h a hora vale 52min30s, CLT art. 73, § 1º, ver ``Shift.night_min``) e
  folgas >= ``weekly_rest_days``. Em semanas parciais, os dias que não são conhecidos (fora do período e
  do histórico) contam como folga, então a regra só exige o que é certo. Com ``collective_agreement`` a
  folga semanal vira média mensal: em cada mês civil coberto pelo período, folgas >=
  ``rest_days_needed_in_month`` proporcional ao trecho conhecido do mês (o limite de dias seguidos
  continua valendo);
- teto de dias do estilo por semana (ex.: 5 no 5x2), descontando os dias trabalhados no histórico;
- travas (``locks``, ver ``models.Lock``): "work" = trabalha no dia (com ``shift_id``, nesse turno; com
  ``entry``/``lunch_start``/``lunch_min``, com esse expediente só naquele dia), "off" = folga no dia. Valem
  mais que o ciclo fixo e entram nas contas do mínimo diário, das folgas da semana, das horas e do
  descanso entre jornadas (com o horário real de cada dia). Se a lei, o estilo, um afastamento ou outra
  trava impedir alguma, só essa trava fica de fora (nível mais alto do objetivo, então só quebra quando é
  impossível): ``status`` "parcial" e ``status_reason`` diz quais. Nunca vira erro. Trava com horário para
  quem trabalha em turnos (sem expediente) é ``ValueError``: use ``shift_id``.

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
00. travas cumpridas (ver acima);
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
- as células da escala trazem o id sintético e ``Schedule.workdays`` guarda os expedientes;
- trava com horário: naquele dia o turno sintético usa o expediente da trava (horas e descanso entre
  jornadas com a entrada e a saída reais do dia) e ``Schedule.day_workdays[(id, data)]`` o guarda.
Com ``workdays`` None, ``resolve_workdays`` é chamado automaticamente: para todas as pessoas quando
``shifts`` está vazio, senão só para quem tem ``entry``/``lunch_start``/``lunch_min`` preenchido (as
outras continuam nos turnos). ``weekly_hours`` sobrescreve ``profile.weekly_hours`` (teto semanal e
minutos por dia); ``workday_options`` vai direto para ``resolve_workdays`` (janelas, almoço, etc.).
Sem expediente flexível, o modelo é exatamente o de antes (mesmas variáveis, na mesma ordem).

Horas extras: esta versão NÃO cria hora extra (``Schedule.overtime_min`` sai vazio).
``allow_overtime=True`` fica para a próxima versão e hoje levanta ``NotImplementedError``.

Etapas e status: com ``daily_minimums`` a etapa 1 otimiza só as travas, a lei dos ciclos fixos e o mínimo
diário (até metade do tempo); o resultado vira teto e dica (todas as variáveis, então a dica é completa)
para a etapa 2, que otimiza o objetivo completo no tempo restante. Em problema grande (mais de
``LNS_FREE_CELLS`` pares pessoa-dia livres) a etapa 2 vira três: até a justiça, + equilíbrio de turnos,
+ folgas emendadas; a última começa com uma busca curta (``LNS_FIRST_MIN``) e segue com busca local em
paralelo (``_lns``), que para sozinha quando não melhora mais; perto do limite inferior, uma busca completa
curta tenta provar o ótimo. Se a soma ponderada dos níveis passar de ``SAFE_OBJECTIVE_BOUND`` (2^53; lojas grandes),
os níveis são quebrados em mais etapas (cada uma fixa o valor achado e passa para a seguinte), em vez de
pesos que estouram o inteiro do CP-SAT. Se uma etapa não achar solução no tempo, fica a solução da etapa
anterior; se nenhuma achar, há uma última tentativa só com lei, mínimo diário e cobertura. A escala nunca
sai vazia por falta de tempo enquanto alguma etapa tiver achado solução.
``Schedule.status`` diz o resultado: "ótima" (todas as etapas provaram o ótimo), "boa" (completa e dentro
das regras, sem prova de ótimo), "parcial" (usada a solução de uma etapa anterior: lei e mínimo diário
tratados, ajustes finos não) ou "sem solução" (nada achado; só os ciclos fixos são preenchidos), e
``Schedule.status_reason`` explica em português, incluindo faltas de mínimo diário/cobertura.

Determinismo: cada chamada ao solver roda com ``random_seed=seed``, um único fio de busca e limite de
tempo determinístico (``max_deterministic_time``; na prática perto de 1–1,5 s de relógio por unidade),
então o mesmo seed e as mesmas entradas dão a mesma escala independentemente da velocidade da máquina.
``time_limit_s`` é o orçamento total em unidades determinísticas; a busca local conta o tempo
determinístico de cada sub-problema + ``LNS_OVERHEAD``. Há uma trava de relógio (3 × o limite da chamada;
2 s nos sub-problemas); se uma máquina muito lenta bater nela, o determinismo deixa de ser garantido.
Paralelismo: só na busca local, com ``LNS_THREADS`` fios FIXOS (não depende do número de núcleos), cada um
resolvendo um sub-problema de um fio, e a escolha da rodada é feita em ordem fixa; por isso o resultado é
o mesmo em 1 ou 8 núcleos (só o relógio muda). A busca paralela do próprio CP-SAT (``num_workers`` > 1) e o
modo intercalado foram descartados: o primeiro não é reprodutível com limite de tempo, o segundo variava
muito de qualidade conforme o seed.

Desempenho (20 pessoas 5x2, 28 dias, mínimo 14 por dia, ``time_limit_s`` 10, máquina de testes com 4
núcleos): antes ~15 s (~30 s no computador do cliente), status "boa"; agora ~3,5-4 s, mesmo status, mesmo
mínimo por dia e folgas emendadas melhores (objetivo da última etapa 100 -> 86).
"""
from __future__ import annotations

import random
from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from ortools.sat.python import cp_model

from dataclasses import replace

from .models import (LOCK_OFF, LOCK_WORK, DailyMinimum, Demand, Employee, Lock, Schedule, Shift, WorkDay, hhmm,
                     past_days, workday_shift_id)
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


# Busca local (LNS) para problemas grandes. Uma busca de um fio do CP-SAT melhora a escala devagar (passos de
# 1 no objetivo, cada um com nova prova); aqui, depois da primeira solução da etapa, rodadas de
# ``LNS_THREADS`` sub-problemas em paralelo: cada um solta um pedaço da escala (algumas pessoas no
# período todo, alguns dias da equipe toda, ou um bloco pessoas x dias), fixa o resto na melhor solução
# e resolve de novo em um fio com limite determinístico. A melhor resposta da rodada (empate: a primeira)
# vira a solução corrente. Os sorteios usam ``random.Random(seed)`` e o número de fios é fixo (não depende
# da máquina), então o resultado é reprodutível. Para quando: o objetivo chega ao limite inferior provado
# (vira "ótima"), ``LNS_STALL_ROUNDS`` rodadas seguidas sem melhora, ou o tempo da etapa acaba (cada
# sub-problema custa o tempo determinístico usado + ``LNS_OVERHEAD``).
LNS_THREADS = 4
LNS_FREE_CELLS = 90  # tamanho alvo (pessoas x dias soltos) de cada sub-problema
LNS_SUB_LIMIT = 0.05
LNS_OVERHEAD = 0.02
LNS_STALL_ROUNDS = 4
LNS_FIRST_MIN, LNS_FIRST_SHARE = 0.3, 0.03  # tempo da primeira solução da etapa: max(0,3; 3% da etapa)
LNS_MAX_SHARE = 0.3  # a busca local usa no máximo 30% de ``time_limit_s``
LNS_POLISH_GAP, LNS_POLISH_SHARE = 10, 0.1  # a até 10 do limite inferior: busca completa com 10% do tempo


def _lns(m: cp_model.CpModel, cells: dict[tuple[int, int], list], start_values: list[int], start_obj: int,
         lower: int, budget: float, seed: int, snapshot) -> tuple[dict | None, float, bool]:
    """Melhora a solução ``start_values`` (valor de cada variável, pelo índice) do objetivo atual de ``m``.

    Devolve (snapshot da melhor solução ou None se não melhorou, tempo determinístico gasto, provou ótimo?).
    """
    if start_obj <= lower:
        return None, 0.0, True
    people = sorted({ei for ei, _ in cells})
    day_ids = sorted({di for _, di in cells})
    n, days = len(people), len(day_ids)
    grow = 1.0  # cresce a cada rodada sem melhora (sub-problemas maiores escapam de ótimos locais)
    rng = random.Random(seed)
    clones = [m.clone() for _ in range(LNS_THREADS)]
    keys = sorted(cells)
    clone_cells = [[(key, [c.get_bool_var_from_proto_index(v.Index()) for v in cells[key]]) for key in keys]
                   for c in clones]

    def draw(kind: int):
        p_size = max(1, min(n, round(LNS_FREE_CELLS * grow / days)))
        w_size = max(1, min(days, round(LNS_FREE_CELLS * grow / n)))
        if kind == 0:
            who = set(rng.sample(people, p_size))
            return lambda ei, di: ei in who
        if kind == 1:
            d0 = rng.randrange(days - w_size + 1)
            lo, hi = day_ids[d0], day_ids[d0 + w_size - 1]
            return lambda ei, di: lo <= di <= hi
        who = set(rng.sample(people, min(n, 2 * p_size)))
        span = min(days, 2 * w_size)
        d0 = rng.randrange(days - span + 1)
        lo, hi = day_ids[d0], day_ids[d0 + span - 1]
        return lambda ei, di: ei in who and lo <= di <= hi

    def solve(j: int, free, values: list[int]):
        c = clones[j]
        c.ClearHints()
        for (ei, di), vs in clone_cells[j]:
            if not free(ei, di):
                for v in vs:
                    c.AddHint(v, values[v.Index()])
        sub = _new_solver(LNS_SUB_LIMIT * grow, seed)
        sub.parameters.fix_variables_to_their_hinted_value = True
        if sub.parameters.max_deterministic_time > 0:  # trava de relógio folgada: o limite é o determinístico
            sub.parameters.max_time_in_seconds = max(sub.parameters.max_time_in_seconds, 2.0)
        status = sub.Solve(c)
        return status, sub

    cur, cur_obj, best = start_values, start_obj, None
    spent, stall, rnd = 0.0, 0, 0
    with ThreadPoolExecutor(max_workers=LNS_THREADS) as pool:
        while spent < budget and stall < LNS_STALL_ROUNDS and cur_obj > lower:
            frees = [draw((rnd * LNS_THREADS + j) % 3) for j in range(LNS_THREADS)]
            results = list(pool.map(lambda j: solve(j, frees[j], cur), range(LNS_THREADS)))
            rnd += 1
            pick = None
            for status, sub in results:
                spent += sub.ResponseProto().deterministic_time + LNS_OVERHEAD
                if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                    obj = int(round(sub.ObjectiveValue()))
                    if obj <= cur_obj and (pick is None or obj < pick[0]):
                        pick = (obj, sub)
            if pick is None or pick[0] == cur_obj:
                stall += 1
                grow = min(grow * 1.5, max(1.0, len(cells) / LNS_FREE_CELLS))
            else:
                stall = 0
            if pick is None:
                continue
            best = snapshot(pick[1])
            cur, cur_obj = best["values"], pick[0]
    return best, spent, cur_obj <= lower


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
    locks: list[Lock] | None = None,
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

    # travas: (pessoa, dia) -> Lock; com horário, o expediente daquele dia vira um turno próprio
    index_of = {emp.id: ei for ei, emp in enumerate(employees)}
    lock_at: dict[tuple[int, int], Lock] = {}
    day_shift: dict[tuple[int, int], Shift] = {}
    day_wd: dict[tuple[int, int], WorkDay] = {}
    for lk in locks or []:
        if lk.employee_id not in index_of:
            raise ValueError(f"Trava para a pessoa {lk.employee_id!r}, que não está na equipe.")
        if lk.kind not in (LOCK_WORK, LOCK_OFF):
            raise ValueError(f"Trava de tipo {lk.kind!r} (use {LOCK_WORK!r} ou {LOCK_OFF!r}).")
        di = (lk.day - start).days
        if not 0 <= di < days:
            continue
        ei = index_of[lk.employee_id]
        if (ei, di) in lock_at and lock_at[ei, di] != lk:
            raise ValueError(f"Duas travas diferentes para {employees[ei].name} em {lk.day:%d/%m}.")
        lock_at[ei, di] = lk
        if lk.kind == LOCK_WORK and lk.has_times:
            base = workdays.get(lk.employee_id) if workdays else None
            if base is None:
                raise ValueError(
                    f"A trava de {employees[ei].name} em {lk.day:%d/%m} tem horário, mas a pessoa trabalha em "
                    "turnos; use shift_id para fixar o turno do dia.")
            wd_day = lk.workday(base)
            if wd_day != base:
                sid = workday_shift_id(lk.employee_id)
                day_wd[ei, di] = wd_day
                day_shift[ei, di] = Shift.from_workday(wd_day, sid, f"Expediente de {employees[ei].name}")

    def shift_at(ei: int, di: int, s: str) -> Shift:
        """Turno ``s`` da pessoa no dia (o expediente do dia, se uma trava mudou o horário)."""
        if s in synthetic and (ei, di) in day_shift:
            return day_shift[ei, di]
        return shifts[s]

    m = cp_model.CpModel()

    x: dict[tuple[int, int, str], cp_model.IntVar] = {}
    work: dict[tuple[int, int], object] = {}  # IntVar ou 0
    fixed: dict[int, bool] = {}
    allowed_of: dict[int, list[str]] = {}
    past: dict[int, dict[date, Shift | bool | None]] = {}
    lock_items: list[tuple[object, int, int, Lock]] = []  # (quebrou?, pessoa, dia, trava); quebrou? = var ou 1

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
            lk = lock_at.get((ei, di))
            brk = m.NewBoolVar(f"lk_{ei}_{di}") if lk is not None else None
            if cycle is not None:
                ct = m.Add(w == (1 if works_on(cycle, emp.cycle_offset, start, d) else 0))
                if brk is not None:
                    ct.OnlyEnforceIf(brk)  # a trava vale mais que o ciclo (o ciclo só volta se ela quebrar)
            if lk is None:
                continue
            # travas: regra dura enquanto der; se a lei ou outra trava impedir, ela "quebra" (nível mais alto
            # do objetivo, então só quebra quando é impossível) e a escala sai como parcial
            lock_items.append((brk, ei, di, lk))
            if lk.kind == LOCK_OFF:
                m.Add(w == 0).OnlyEnforceIf(brk.Not())
            elif lk.shift_id is not None:
                v = x.get((ei, di, lk.shift_id))
                if v is None:  # turno que a pessoa não pode fazer
                    m.Add(brk == 1)
                else:
                    m.Add(v == 1).OnlyEnforceIf(brk.Not())
            else:
                m.Add(w == 1).OnlyEnforceIf(brk.Not())
        for di, d in enumerate(dates):  # trava "trabalha" em dia de férias/afastamento: não dá para cumprir
            lk = lock_at.get((ei, di))
            if lk is not None and lk.kind == LOCK_WORK and isinstance(work[ei, di], int):
                lock_items.append((1, ei, di, lk))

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
                    for di in range(days - gap_days):
                        gap = gap_days * 1440 + shift_at(ei, di + gap_days, s2).start - _abs_end(shift_at(ei, di, s1))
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
                    if v is not None and gap_days * 1440 + shift_at(ei, di, s2).start - _abs_end(s1) < rest_of[di]:
                        _forbid(ei, v)

        # horas semanais (todas as semanas, inclusive parciais, somando o período anterior)
        for idx, _full, monday in weeks:
            wp = wprof(monday)
            cap = int(wp.weekly_hours * 60 + 1e-9)
            before = [past[ei].get(monday + timedelta(days=k)) for k in range(7)
                      if monday + timedelta(days=k) < start]
            before = [s for s in before if isinstance(s, Shift)]
            # hora noturna reduzida (CLT art. 73, § 1º): se a semana tem algum minuto noturno possível, a conta
            # é feita em 7 x minutos computados (exata em inteiros); sem noite, a conta é a de sempre
            night = any(s.night_min for s in before) or any(
                shift_at(ei, di, s).night_min for di in idx for s in allowed_of[ei])
            val = (lambda sh: sh.computed_x7) if night else (lambda sh: sh.worked_min)
            if night:
                cap *= 7
            hist_min = sum(val(s) for s in before)
            minutes = sum(val(shift_at(ei, di, s)) * xv(ei, di, s) for di in idx for s in allowed_of[ei])
            if isinstance(minutes, int):
                continue
            if fixed[ei]:
                top = sum(max(val(shift_at(ei, di, s)) for s in allowed_of[ei]) for di in idx) + hist_min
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

    lock_vars = [b for b, *_ in lock_items if not isinstance(b, int)]
    levels: list[tuple[str, list, int]] = [
        ("travas", lock_vars, len(lock_vars)),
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
    top_names = ("travas", "lei", "mínimo diário", "maior falta diária")

    # Etapas: com mínimo diário, a etapa 1 otimiza só as travas, a lei dos ciclos fixos e o mínimo (até
    # metade do tempo). Com o objetivo inteiro de uma vez a busca se perde nos níveis de baixo e não acha o
    # revezamento justo (ex.: 7 pessoas, mínimo 5, 4 semanas). Depois vem o objetivo completo; se a soma
    # ponderada passar de SAFE_OBJECTIVE_BOUND (lojas grandes), ele é quebrado em mais etapas.
    # Cada etapa resolvida vira teto (objetivo <= valor achado) e dica (hint) para a seguinte.
    cells: dict[tuple[int, int], list] = {}  # variáveis de decisão de cada (pessoa, dia), para o LNS
    for (ei, di, _s), v in x.items():
        cells.setdefault((ei, di), []).append(v)
    for (ei, di), w in work.items():
        if not isinstance(w, int):
            cells[ei, di].append(w)
    big = len(cells) > LNS_FREE_CELLS  # problema grande: busca local (LNS) depois da primeira solução
    plan: list[tuple[list, bool]] = []  # (níveis, é etapa de preparo?)
    if daily_short:
        plan += [(g, True) for g in _partition(levels[:len(top_names)])]
    if big:
        # problema grande: até a justiça numa etapa, o equilíbrio de turnos em outra (a busca de um fio prova
        # os dois rápido) e as folgas emendadas, que a busca local (LNS) melhora aos poucos, na última
        plan += [(g, False) for g in _partition(levels[:-2])]
        for upto in (len(levels) - 1, len(levels)):  # + equilíbrio de turnos; + folgas emendadas
            if levels[upto - 1][1]:  # nível sem termos (ex.: equipe só de expediente) não ganha etapa própria
                plan += [(g, False) for g in _partition(levels[:upto])][-1:]
    else:
        plan += [(g, False) for g in _partition(levels)]

    all_vars = [m.get_int_var_from_proto_index(i) for i in range(len(m.Proto().variables))]

    def snapshot(solver: cp_model.CpSolver) -> dict:
        return {
            "obj": int(round(solver.ObjectiveValue())),
            "x": {key: solver.Value(v) for key, v in x.items()},
            # todas as variáveis (também as auxiliares): a dica da etapa seguinte fica completa e viável
            "values": list(solver.ResponseProto().solution),
            "levels": {name: solver.Value(sum(terms)) for name, terms, _ in levels if terms},
            "broken": [i for i, (b, *_r) in enumerate(lock_items) if isinstance(b, int) or solver.Value(b)],
        }

    budget = float(time_limit_s)
    remaining = budget
    best: dict | None = None
    statuses: list[int] = []
    failed: tuple[int, list] | None = None  # (status, níveis) da etapa que não achou solução
    for k, (group, prep) in enumerate(plan):
        if prep:
            limit = budget / 2 / sum(1 for _, p in plan if p)
        else:
            limit = remaining / sum(1 for _, p in plan[k:] if not p)
        expr, _bound = _weighted(group)
        m.Minimize(expr)
        lns = big and k == len(plan) - 1  # busca local só na última etapa (folgas emendadas) dos grandes
        first = min(limit, max(LNS_FIRST_MIN, LNS_FIRST_SHARE * limit)) if lns else limit
        solver = _new_solver(first, seed)
        status = solver.Solve(m)
        used = solver.ResponseProto().deterministic_time
        if status == cp_model.UNKNOWN and limit - used > 0.05:  # nada achado ainda: usa o resto da etapa
            solver = _new_solver(limit - used, seed)
            status = solver.Solve(m)
            used += solver.ResponseProto().deterministic_time
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            failed = (status, group)
            break
        sol = snapshot(solver)
        if status == cp_model.FEASIBLE and lns and limit - used > 0:
            lower = int(-(-solver.BestObjectiveBound() // 1))
            lns_budget = min(limit - used, LNS_MAX_SHARE * budget)
            improved, spent, proved = _lns(m, cells, sol["values"], sol["obj"], lower, lns_budget, seed, snapshot)
            used += spent
            sol = improved or sol
            if proved:
                status = cp_model.OPTIMAL
            # perto do limite inferior: uma busca completa a partir da melhor solução costuma provar o ótimo
            polish = min(limit - used, LNS_POLISH_SHARE * budget)
            if not proved and sol["obj"] - lower <= LNS_POLISH_GAP and polish > 0.05:
                m.ClearHints()
                for v, val in zip(all_vars, sol["values"]):
                    m.AddHint(v, val)
                solver = _new_solver(polish, seed)
                st2 = solver.Solve(m)
                used += solver.ResponseProto().deterministic_time
                if st2 in (cp_model.OPTIMAL, cp_model.FEASIBLE) and int(round(solver.ObjectiveValue())) <= sol["obj"]:
                    sol = snapshot(solver)
                    status = st2
        statuses.append(status)
        best = sol
        remaining = max(remaining - used, budget / 2) if prep else max(remaining - used, 0.0)
        if k + 1 < len(plan):
            m.Add(expr <= sol["obj"])
            m.ClearHints()
            for v, val in zip(all_vars, sol["values"]):
                m.AddHint(v, val)

    if best is None and failed is not None and failed[0] == cp_model.UNKNOWN:
        # nada achado no tempo: última tentativa só com as travas, a lei, o mínimo diário e a cobertura
        expr, _bound = _weighted(levels[:len(top_names) + 1])
        m.Minimize(expr)
        m.ClearHints()
        solver = _new_solver(max(1.0, budget / 2), seed)
        status = solver.Solve(m)
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            statuses.append(status)
            best = snapshot(solver)

    schedule = Schedule(start, days, workdays=dict(workdays))
    for ei, emp in enumerate(employees):
        for di, d in enumerate(dates):
            chosen = None
            if best is not None:
                for s in allowed_of[ei]:
                    if best["x"].get((ei, di, s)):
                        chosen = s
                        break
            elif fixed[ei] and not isinstance(work[ei, di], int):
                # sem solução no tempo: mantém o ciclo com o primeiro turno permitido
                cycle = cycle_for(emp.pattern, emp.custom_cycle)
                if works_on(cycle, emp.cycle_offset, start, d):
                    chosen = allowed_of[ei][0]
            schedule.cells[(emp.id, d)] = chosen
            if chosen is not None and chosen in synthetic and (ei, di) in day_wd:
                schedule.day_workdays[(emp.id, d)] = day_wd[ei, di]

    best_values = best["levels"] if best else {}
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
        skipped = [name for name, terms, _ in failed[1] if terms and name not in top_names]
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
    if best is not None and best["broken"]:
        quebradas = [lock_items[i] for i in best["broken"]]
        desc = []
        for _b, ei, di, lk in quebradas[:6]:
            what = "folga" if lk.kind == LOCK_OFF else "trabalha"
            if lk.kind == LOCK_WORK and (ei, di) in day_wd:
                what += f" às {hhmm(day_wd[ei, di].entry)}"
            elif lk.kind == LOCK_WORK and lk.shift_id:
                what += f" no turno {lk.shift_id}"
            desc.append(f"{employees[ei].name} em {dates[di]:%d/%m} ({what})")
        more = f" e mais {len(quebradas) - 6}" if len(quebradas) > 6 else ""
        schedule.status = STATUS_PARTIAL
        schedule.status_reason = (
            f"Não deu para cumprir {len(quebradas)} trava(s) sem quebrar a lei, o estilo de escala ou um "
            f"afastamento: {'; '.join(desc)}{more}. Essas travas ficaram de fora; o resto da escala segue as "
            "outras travas. Revise essas travas (ex.: dias seguidos, folgas da semana, descanso de 11 h). "
            + schedule.status_reason)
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
