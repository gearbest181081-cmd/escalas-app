"""Correções da análise de 04/12/2026: P1 (status e escala nunca vazia), P2 (histórico), P4 (perfil por
data), P3 (D02 com norma coletiva), P5 (jornada diária e intervalo) e menores (D04, turno apagado)."""
from dataclasses import replace
from datetime import date, timedelta


from escalas import generator
from escalas.generator import generate
from escalas.models import DailyMinimum, Demand, Employee, Schedule, Shift, WorkDay, workday_shift_id
from escalas.rules import legal_profile, legal_profile_timeline, rest_days_needed_in_month
from escalas.validator import validate

PROFILE = legal_profile(date(2026, 12, 16))  # 42 h, 2 folgas
START = date(2026, 12, 21)  # segunda
LEGAL = {"J01", "D01", "D02", "D03", "D04", "J02"}
LOJA = {"M": Shift("M", "Manhã", 8 * 60, 16 * 60), "T": Shift("T", "Tarde", 12 * 60, 20 * 60),
        "N": Shift("N", "Noite", 22 * 60, 6 * 60)}
STATUSES = {"ótima", "boa", "parcial", "sem solução"}


def _equipe(n):
    return [Employee(f"e{i}", f"Pessoa {i}", "vendedor") for i in range(n)]


def _codes(alerts):
    return {a.code for a in alerts}


def _sched(start, codes, emp="e1", shifts_map=None):
    s = Schedule(start, len(codes))
    for i, c in enumerate(codes):
        s.cells[(emp, start + timedelta(days=i))] = None if c == "F" else (shifts_map or {}).get(c, c)
    return s


def _por_dia(sched, emps, days, start=START):
    return [sum(1 for e in emps if sched.shift_of(e.id, start + timedelta(days=i))) for i in range(days)]


# ---------------- P1 ----------------

def test_status_otima_em_problema_pequeno():
    sched = generate(START, 7, _equipe(2), LOJA, [Demand("M", "vendedor", 1)], PROFILE, time_limit_s=2)
    assert sched.status == "ótima" and sched.status_reason


def _limitar_chamadas(monkeypatch, ok_calls):
    """As primeiras ``ok_calls`` chamadas ao solver rodam normalmente; as outras ficam sem tempo."""
    real = generator._new_solver
    calls = {"n": 0}

    def fake(limit, seed):
        calls["n"] += 1
        solver = real(limit, seed)
        if calls["n"] > ok_calls:
            solver.parameters.max_deterministic_time = 0.0
            solver.parameters.max_time_in_seconds = 0.0
        return solver

    monkeypatch.setattr(generator, "_new_solver", fake)
    return calls


def test_etapa_2_sem_tempo_usa_a_etapa_1_e_nunca_devolve_vazio(monkeypatch):
    _limitar_chamadas(monkeypatch, 1)
    emps = _equipe(7)
    mins = [DailyMinimum(5)]
    sched = generate(START, 14, emps, LOJA, [], PROFILE, time_limit_s=2, daily_minimums=mins)
    assert sched.status == "parcial"
    assert "etapa anterior" in sched.status_reason
    assert min(_por_dia(sched, emps, 14)) == 5  # solução da etapa 1, não todo mundo de folga
    assert not (_codes(validate(sched, emps, LOJA, PROFILE, daily_minimums=mins)) & (LEGAL | {"C04"}))


def test_sem_solucao_no_tempo_avisa_e_mantem_ciclos_fixos(monkeypatch):
    _limitar_chamadas(monkeypatch, 0)
    emps = _equipe(3) + [Employee("c", "Ciclo", "vendedor", "6x2")]
    sched = generate(START, 14, emps, LOJA, [], PROFILE, time_limit_s=1, daily_minimums=[DailyMinimum(2)])
    assert sched.status == "sem solução"
    assert "tempo" in sched.status_reason
    assert sum(1 for i in range(14) if sched.shift_of("c", START + timedelta(days=i))) == 12  # 6x2 em 14 dias


def test_pesos_grandes_viram_etapas_sem_overflow(monkeypatch):
    levels = [("a", [1], 10 ** 6), ("b", [1], 10 ** 6), ("c", [1], 10 ** 6), ("d", [1], 10 ** 6)]
    groups = generator._partition(levels)
    assert len(groups) == 2 and all(generator._weighted(g)[1] <= generator.SAFE_OBJECTIVE_BOUND for g in groups)
    # forçando um teto baixo o objetivo é resolvido em várias etapas e a escala continua boa
    monkeypatch.setattr(generator, "SAFE_OBJECTIVE_BOUND", 10 ** 4)
    emps = _equipe(7)
    emps[0].preferred_shift = "T"
    mins = [DailyMinimum(5)]
    sched = generate(START, 14, emps, LOJA, [], PROFILE, time_limit_s=3, daily_minimums=mins)
    assert sched.status in {"ótima", "boa"}
    assert _por_dia(sched, emps, 14) == [5] * 14
    assert {sched.shift_of("e0", START + timedelta(days=i)) for i in range(14)} - {None} == {"T"}
    assert not (_codes(validate(sched, emps, LOJA, PROFILE, daily_minimums=mins)) & LEGAL)


def test_equipe_grande_tempo_curto_nao_sai_vazia():
    emps = _equipe(20)
    sched = generate(date(2027, 3, 1), 31, emps, {"M": LOJA["M"], "T": LOJA["T"]}, [], PROFILE,
                     time_limit_s=1, daily_minimums=[DailyMinimum(12)])
    assert sched.status in STATUSES - {"sem solução"}
    assert min(_por_dia(sched, emps, 31, date(2027, 3, 1))) >= 12


# ---------------- P2 ----------------

INICIO_QUARTA = date(2027, 9, 1)  # quarta


def test_semana_que_cruza_o_mes_usa_o_historico():
    # seg 30/08 e ter 31/08 trabalhados; no período, qua a sáb trabalhados e domingo de folga:
    # a semana tem 6 dias de trabalho e 1 folga
    hist = _sched(date(2027, 8, 25), "FMMMMMM")  # 25/08 folga, 26/08 a 31/08 trabalhados (6 dias)
    atual = _sched(INICIO_QUARTA, "MMMMF")
    emp = [Employee("e1", "Ana", "caixa")]
    sem = validate(atual, emp, LOJA, PROFILE)
    assert not (_codes(sem) & {"D01", "D03"})  # sem histórico não dá para saber
    com = validate(atual, emp, LOJA, PROFILE, history=hist)
    d01 = [a for a in com if a.code == "D01"]
    assert len(d01) == 1 and d01[0].day == INICIO_QUARTA and "30/08" in d01[0].message
    d03 = [a for a in com if a.code == "D03"]  # 6 dias do histórico + 1 = 7 seguidos
    assert len(d03) == 1 and d03[0].day == INICIO_QUARTA


def test_d04_na_virada_do_periodo():
    hist = _sched(date(2027, 8, 31), "N")  # sai às 06:00 de 01/09
    atual = _sched(INICIO_QUARTA, "TFFFF")  # entra 12:00: 6 h de descanso
    alerts = validate(atual, [Employee("e1", "Ana", "caixa")], LOJA, PROFILE, history=hist)
    d04 = [a for a in alerts if a.code == "D04"]
    assert len(d04) == 1 and d04[0].day == INICIO_QUARTA and "6h00" in d04[0].message


def test_semanas_parciais_sao_conferidas_sem_historico():
    inicio_terca = date(2027, 3, 2)
    # terça a domingo (6 dias) trabalhados: mesmo que a segunda tenha sido folga, falta 1 folga e 48 h > 42 h
    alerts = validate(_sched(inicio_terca, "MMMMMM"), [Employee("e1", "Ana", "caixa")], LOJA, PROFILE)
    assert {"D01", "J01"} <= _codes(alerts)
    # quarta a domingo (5 dias): seg e ter podem ter sido folga, então nada é certo
    alerts = validate(_sched(INICIO_QUARTA, "MMMMM"), [Employee("e1", "Ana", "caixa")], LOJA, PROFILE)
    assert not (_codes(alerts) & {"D01", "J01"})


def test_gerador_respeita_o_historico():
    hist = Schedule(date(2027, 8, 18), 14)
    for i in range(14):
        d = date(2027, 8, 18) + timedelta(days=i)
        hist.cells[("e0", d)] = "M" if d >= date(2027, 8, 26) else None  # 26 a 31/08: 6 dias seguidos
        hist.cells[("e1", d)] = "N" if d == date(2027, 8, 31) else None  # sai 06:00 de 01/09
    emps = [replace(e, allowed_shifts=("M", "T")) for e in _equipe(2)]
    shifts = LOJA  # a noite existe (está no histórico), mas ninguém a faz neste período
    mins = [DailyMinimum(2)]
    sched = generate(INICIO_QUARTA, 12, emps, shifts, [], PROFILE, time_limit_s=2, daily_minimums=mins,
                     history=hist)
    assert sched.shift_of("e0", INICIO_QUARTA) is None  # já tinha 6 dias seguidos
    assert sched.shift_of("e1", INICIO_QUARTA) is None  # 11 h de descanso depois da noite
    # semana 30/08 a 05/09: e0 já trabalhou seg e ter, então no máximo 3 dias de qua a dom
    assert sum(1 for k in range(5) if sched.shift_of("e0", INICIO_QUARTA + timedelta(days=k))) <= 3
    alerts = validate(sched, emps, shifts, PROFILE, daily_minimums=mins, history=hist)
    assert not (_codes(alerts) & LEGAL)


# ---------------- P4 ----------------

SEIS_E_MEIA = {"S": Shift("S", "7h20", 8 * 60, 15 * 60 + 20)}  # 440 min: 6 dias = 44 h


def test_validador_usa_o_perfil_de_cada_semana():
    inicio = date(2026, 12, 7)
    codes = "SSSSSSF" * 3  # 07 a 27/12: 44 h e 1 folga por semana
    emp = [Employee("e1", "Ana", "caixa")]
    alerts = validate(_sched(inicio, codes), emp, SEIS_E_MEIA, legal_profile)
    weeks = {(a.code, a.day) for a in alerts if a.code in {"J01", "D01"}}
    # semanas de 07/12 e 14/12 começam antes de 16/12: 44 h e 1 folga valem; a de 21/12 já é 42 h e 2 folgas
    assert weeks == {("J01", date(2026, 12, 21)), ("D01", date(2026, 12, 21))}
    # com o perfil único de 42 h, todas as semanas alertam
    fixo = validate(_sched(inicio, codes), emp, SEIS_E_MEIA, PROFILE)
    assert len([a for a in fixo if a.code == "J01"]) == 3


def test_gerador_usa_o_perfil_de_cada_semana():
    inicio = date(2026, 12, 7)
    shifts = {"L": Shift("L", "8h48", 8 * 60, 16 * 60 + 48)}  # 528 min: 5 dias = 44 h
    emps = [Employee("e1", "Ana", "caixa")]
    sched = generate(inicio, 21, emps, shifts, [], legal_profile, time_limit_s=2, daily_minimums=[DailyMinimum(1)])
    por_semana = [sum(1 for k in range(7) if sched.shift_of("e1", inicio + timedelta(days=7 * w + k)))
                  for w in range(3)]
    assert por_semana == [5, 5, 4]  # 44 h até a semana de 14/12; 42 h a partir de 21/12
    assert not (_codes(validate(sched, emps, shifts, legal_profile)) & LEGAL)


def test_timeline_com_ajustes_do_cliente():
    at = legal_profile_timeline(collective_agreement=True)
    assert at(date(2026, 12, 15)).weekly_hours == 44 and at(date(2026, 12, 15)).collective_agreement
    assert at(date(2027, 12, 16)).weekly_hours == 40
    assert rest_days_needed_in_month(PROFILE, 2027, 1) == 9
    assert rest_days_needed_in_month(legal_profile, 2026, 12) == 7  # 15 dias de 1 folga + 16 de 2


# ---------------- P3 ----------------

def test_d02_folgas_no_mes_com_norma_coletiva():
    ca = replace(PROFILE, collective_agreement=True)
    inicio = date(2027, 2, 1)  # fevereiro de 2027: 28 dias, mínimo 8 folgas
    emp = [Employee("e1", "Ana", "caixa")]
    poucas = "MMMMMMF" * 4  # 4 folgas
    alerts = validate(_sched(inicio, poucas), emp, LOJA, ca)
    d02 = [a for a in alerts if a.code == "D02"]
    assert len(d02) == 1 and d02[0].level == "violacao" and "8" in d02[0].message
    assert "D01" not in _codes(alerts)
    certas = "MMMMMFF" * 4  # 8 folgas
    assert "D02" not in _codes(validate(_sched(inicio, certas), emp, LOJA, ca))
    # sem norma coletiva vale a regra semanal (D01), não a mensal
    assert "D02" not in _codes(validate(_sched(inicio, poucas), emp, LOJA, PROFILE))


def test_d02_mes_parcial_so_alerta_o_que_e_certo():
    ca = replace(PROFILE, collective_agreement=True)
    # 15 dias de fevereiro, todos trabalhados: mesmo com os outros 13 de folga, 13 >= 8: sem D02 certo
    alerts = validate(_sched(date(2027, 2, 1), "M" * 15), [Employee("e1", "Ana", "caixa")], LOJA, ca)
    assert "D02" not in _codes(alerts)
    # 22 dias seguidos trabalhados: no máximo 6 folgas no mês
    alerts = validate(_sched(date(2027, 2, 1), "M" * 22), [Employee("e1", "Ana", "caixa")], LOJA, ca)
    assert "D02" in _codes(alerts)


# ---------------- P5 ----------------

def _alertas_do_turno(shift, dias="SSSSSFF", emp=None):
    emp = emp or Employee("e1", "Ana", "caixa")
    return validate(_sched(START, dias), [emp], {"S": shift}, replace(PROFILE, weekly_hours=60))


def test_dia_acima_de_10h_e_violacao():
    longo = Shift("S", "Longo", 8 * 60, 20 * 60, 60)  # 11 h trabalhadas
    j02 = [a for a in _alertas_do_turno(longo) if a.code == "J02"]
    assert len(j02) == 1 and j02[0].level == "violacao" and "10h00" in j02[0].message
    dez = Shift("S", "10h", 8 * 60, 19 * 60, 60)
    assert "J02" not in _codes(_alertas_do_turno(dez))
    # 8h24 (42 h em 5 dias) não alerta, nem com expediente flexível
    wd = WorkDay(7 * 60 + 36, 12 * 60, 120, 504)
    s = Schedule(START, 7, workdays={"e1": wd})
    for i in range(5):
        s.cells[("e1", START + timedelta(days=i))] = workday_shift_id("e1")
    assert not (_codes(validate(s, [Employee("e1", "Ana", "caixa")], {}, PROFILE)) & {"J02", "L01", "L03"})


def test_12x36_acima_de_10h_depende_de_acordo():
    plantao = Shift("S", "Plantão", 7 * 60, 19 * 60, 60)
    j02 = [a for a in _alertas_do_turno(plantao, "SFSFSFS", Employee("e1", "Vigia", "vigia", "12x36"))
           if a.code == "J02"]
    assert len(j02) == 1 and j02[0].level == "depende_de_acordo" and "59-A" in j02[0].reference


def test_intervalo_do_turno():
    curto = Shift("S", "Almoço curto", 8 * 60, 16 * 60 + 30, 30)  # 8 h com 30 min
    l01 = [a for a in _alertas_do_turno(curto) if a.code == "L01"]
    assert len(l01) == 1 and l01[0].level == "depende_de_acordo"
    minimo = Shift("S", "Almoço 20", 8 * 60, 16 * 60 + 20, 20)
    assert [a.level for a in _alertas_do_turno(minimo) if a.code == "L01"] == ["violacao"]
    longo = Shift("S", "Almoço 3h", 8 * 60, 19 * 60, 180)
    assert [a.level for a in _alertas_do_turno(longo) if a.code == "L01"] == ["depende_de_acordo"]
    ok = Shift("S", "Almoço 1h", 8 * 60, 17 * 60, 60)
    assert not (_codes(_alertas_do_turno(ok)) & {"L01", "L03"})
    meio = Shift("S", "5 h", 8 * 60, 13 * 60 + 10, 10)  # 5 h com 10 min
    l03 = [a for a in _alertas_do_turno(meio) if a.code == "L03"]
    assert len(l03) == 1 and l03[0].level == "violacao"
    assert "L03" not in _codes(_alertas_do_turno(Shift("S", "5 h", 8 * 60, 13 * 60 + 15, 15)))


def test_hora_extra_lancada_conta_no_teto_diario():
    s = _sched(START, "MMMMMFF")
    s.overtime_min[("e1", START)] = 150  # 8 h + 2h30
    j02 = [a for a in validate(s, [Employee("e1", "Ana", "caixa")], LOJA, PROFILE) if a.code == "J02"]
    assert len(j02) == 1 and j02[0].day == START


# ---------------- menores ----------------

def test_d04_texto_usa_o_descanso_do_perfil():
    perfil = replace(PROFILE, rest_between_shifts_min=720)
    alerts = validate(_sched(START, "TMFFFFF"), [Employee("e1", "Ana", "caixa")], LOJA, perfil)  # 12 h de descanso
    assert not any(a.code == "D04" for a in alerts)
    alerts = validate(_sched(START, "NTFFFFF"), [Employee("e1", "Ana", "caixa")], LOJA, perfil)
    d04 = [a for a in alerts if a.code == "D04"]
    assert len(d04) == 1 and "12h00" in d04[0].message and "11h" not in d04[0].message


def test_turno_apagado_nao_quebra_e_alerta():
    s = _sched(START, "MXXMMFF")  # "X" foi apagado
    alerts = validate(s, [Employee("e1", "Ana", "caixa")], LOJA, PROFILE, daily_minimums=[DailyMinimum(1)])
    t01 = [a for a in alerts if a.code == "T01"]
    assert len(t01) == 1 and t01[0].day == START + timedelta(days=1) and "'X'" in t01[0].message
    # o dia conta como trabalhado (sem C04), mas sem horas
    assert not any(a.code == "C04" and a.day == START + timedelta(days=1) for a in alerts)


# ---------------- QA 04/12: 5x2 com equipe maior que o mínimo ----------------

def test_5x2_com_sobra_de_equipe_fecha_cinco_dias_por_semana():
    """Antes, com 7 pessoas e mínimo 3 o gerador dava só 2-4 dias por semana (horas semanais muito abaixo)."""
    emps = [Employee(f"p{i}", f"P{i}", "equipe", entry=8 * 60, lunch_start=12 * 60) for i in range(7)]
    sched = generate(date(2026, 12, 21), 14, emps, {}, [], PROFILE, time_limit_s=6, daily_minimums=[DailyMinimum(3)])
    for e in emps:
        for sem in (date(2026, 12, 21), date(2026, 12, 28)):
            dias = sum(1 for k in range(7) if sched.shift_of(e.id, sem + timedelta(days=k)))
            assert dias == 5, (e.id, sem, dias)
    assert min(_por_dia(sched, emps, 14)) >= 3


def test_sem_pessoas_nao_diz_otima():
    sched = generate(START, 7, [], {}, [], PROFILE, daily_minimums=[DailyMinimum(3)])
    assert sched.status == "sem solução" and "pessoa" in sched.status_reason
