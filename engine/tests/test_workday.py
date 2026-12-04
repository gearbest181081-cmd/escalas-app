from dataclasses import replace
from datetime import date, timedelta

from escalas.generator import generate
from escalas.models import DailyMinimum, Employee, Schedule, Shift, WorkDay, daily_work_min, workday_shift_id
from escalas.rules import legal_profile
from escalas.validator import validate
from escalas.workday import presence_curve, resolve_workdays

PROFILE = legal_profile(date(2026, 12, 16))  # 42 h
START = date(2026, 12, 21)  # segunda
LEGAL = {"J01", "D01", "D03", "D04"}


def h(hh, mm=0):
    return hh * 60 + mm


def _codes(alerts):
    return {a.code for a in alerts}


def _semana(emp_id, wd, dias="TTTTTFF"):
    s = Schedule(START, 7, workdays={emp_id: wd})
    for i, c in enumerate(dias):
        s.cells[(emp_id, START + timedelta(days=i))] = workday_shift_id(emp_id) if c == "T" else None
    return s


def test_42h_entrada_0736_almoco_12_14_sai_18h_e_j02_sem_norma():
    assert daily_work_min(42, 5) == 504
    wd = WorkDay(entry=h(7, 36), lunch_start=h(12), lunch_min=120, work_min=504)
    assert wd.exit == h(18) and wd.lunch_end == h(14) and wd.validate() == []
    sh = Shift.from_workday(wd)
    assert (sh.start, sh.end, sh.worked_min) == (h(7, 36), h(18), 504)

    emp = Employee("ana", "Ana", "caixa")
    alerts = validate(_semana("ana", wd), [emp], {}, PROFILE)
    assert not (_codes(alerts) & (LEGAL | {"L01", "L02"}))  # 5 x 504 = 42 h: sem J01
    assert "J02" not in _codes(alerts)  # 8h24 com 42 h/semana não gera alerta


def test_40h_entrada_8h_almoco_2h_sai_18h_sem_j02():
    assert daily_work_min(40, 5) == 480
    wd = WorkDay(h(8), h(12), 120, daily_work_min(40, 5))
    assert wd.exit == h(18)
    p40 = replace(PROFILE, weekly_hours=40)  # empresa escolhe 40 h antes de 2027
    alerts = validate(_semana("bia", wd), [Employee("bia", "Bia", "caixa")], {}, p40)
    assert alerts == []


def test_almocos_livres_10_12_e_11_13_aceitos():
    for inicio in (h(10), h(11)):
        wd = WorkDay(h(7, 36), inicio, 120, 504)
        assert wd.validate() == []
        assert wd.exit == h(18)
        alerts = validate(_semana("c", wd), [Employee("c", "C", "caixa")], {}, PROFILE)
        assert not (_codes(alerts) & {"L01", "L02"})


def test_l02_almoco_fora_do_expediente_e_l01_almoco_curto():
    antes = WorkDay(h(9), h(8), 60, 480)
    depois = WorkDay(h(8), h(16, 30), 60, 480)
    assert antes.validate() and depois.validate()
    for wd in (antes, depois):
        a = validate(_semana("d", wd), [Employee("d", "D", "caixa")], {}, PROFILE)
        assert any(x.code == "L02" and x.level == "violacao" for x in a)
    curto = WorkDay(h(8), h(12), 30, 480)
    a = validate(_semana("d", curto), [Employee("d", "D", "caixa")], {}, PROFILE)
    l01 = [x for x in a if x.code == "L01"]
    assert len(l01) == 1 and l01[0].level == "depende_de_acordo" and "CLT art. 71" in l01[0].reference


def test_escalonamento_automatico_6_pessoas_entre_3_e_5_presentes():
    emps = [Employee(f"e{i}", f"P{i}", "vendedor") for i in range(6)]
    auto = resolve_workdays(emps, PROFILE, time_limit_s=1)
    for wd in auto.values():
        assert wd.work_min == 504 and wd.validate() == []
        assert wd.entry % 30 == 0 and h(7) <= wd.entry and wd.exit <= h(20)
        assert 60 <= wd.lunch_min <= 120 and h(10) <= wd.lunch_start and wd.lunch_end <= h(15)
    meio_dia = presence_curve(auto, h(11), h(14))
    assert 3 <= min(meio_dia) and max(meio_dia) <= 5
    # todo mundo no mesmo almoço: a loja esvazia
    mesmo = resolve_workdays([replace(e, entry=h(8), lunch_start=h(12)) for e in emps], PROFILE)
    assert min(presence_curve(mesmo, h(11), h(14))) == 0
    # a janela de funcionamento inteira fica coberta
    assert min(presence_curve(auto, h(7), h(19, 54))) >= 1


def test_respeita_o_definido_e_escolhe_so_o_que_esta_em_branco():
    emps = [
        Employee("fixo", "Fixo", "v", entry=h(7, 36), lunch_start=h(12), lunch_min=120),
        Employee("so_entrada", "SE", "v", entry=h(9)),
        Employee("so_almoco", "SA", "v", lunch_start=h(13), lunch_min=60),
        Employee("livre", "L", "v"),
    ]
    r = resolve_workdays(emps, PROFILE, time_limit_s=1)
    assert r["fixo"] == WorkDay(h(7, 36), h(12), 120, 504) and r["fixo"].exit == h(18)
    assert r["so_entrada"].entry == h(9) and r["so_entrada"].lunch_min == 90
    assert r["so_almoco"].lunch_start == h(13) and r["so_almoco"].lunch_min == 60
    assert r["so_almoco"].entry % 30 == 0 and r["so_almoco"].validate() == []
    assert all(w.validate() == [] for w in r.values())


def test_presenca_minima_no_almoco():
    emps = [Employee(f"e{i}", f"P{i}", "v") for i in range(6)]
    # 6 pessoas, mínimo de 5 por dia (1 de folga): pelo menos 3 presentes no almoço em qualquer dia
    r = resolve_workdays(emps, PROFILE, daily_minimums=[DailyMinimum(5)], lunch_min_present=3, time_limit_s=1)
    curve = presence_curve(r, h(10), h(15))
    assert min(curve) >= 3 + 1


def test_determinismo():
    emps = [Employee(f"e{i}", f"P{i}", "v") for i in range(8)]
    a = resolve_workdays(emps, PROFILE, time_limit_s=0.5, seed=4)
    b = resolve_workdays(emps, PROFILE, time_limit_s=0.5, seed=4)
    assert a == b


def test_gerador_com_workday_42h_respeita_horas_e_descanso():
    emps = [Employee(f"e{i}", f"P{i}", "vendedor") for i in range(7)]
    wds = {e.id: WorkDay(h(7, 36), h(12), 120, 504) for e in emps}
    wds["e5"] = WorkDay(h(10), h(14), 60, 504)  # sai 19:24
    mins = [DailyMinimum(5)]  # 7 pessoas x 5 dias = 35 = 5 por dia: todos trabalham 5 dias
    sched = generate(START, 14, emps, {}, [], PROFILE, time_limit_s=1, daily_minimums=mins, workdays=wds)
    assert sched.workdays == wds
    for e in emps:  # 5 dias de 504 min = 42 h por semana
        for w in range(2):
            dias = [sched.shift_of(e.id, START + timedelta(days=7 * w + k)) for k in range(7)]
            assert sum(1 for c in dias if c) == 5
            assert all(c in (None, workday_shift_id(e.id)) for c in dias)
    alerts = validate(sched, emps, {}, PROFILE, daily_minimums=mins)
    assert not (_codes(alerts) & (LEGAL | {"C04", "L01", "L02"}))
    assert "J02" not in _codes(alerts)  # e5 sai 19:24 mas continua 8h24


def test_gerador_respeita_11h_de_descanso_com_expediente_real():
    # "a": 13:00 + 504 min + 1 h de almoço => sai 22:24; descanso até 13:00 = 14h36 (ok todo dia).
    # "b": 08:00 + 780 min + 2 h => sai 23:00; descanso até 08:00 = 9 h: nunca dois dias seguidos.
    emps = [Employee("a", "A", "v"), Employee("b", "B", "v")]
    wds = {"a": WorkDay(h(13), h(17), 60, 504), "b": WorkDay(h(8), h(12), 120, 780)}
    sched = generate(START, 14, emps, {}, [], replace(PROFILE, weekly_hours=60), time_limit_s=1,
                     daily_minimums=[DailyMinimum(2)], workdays=wds)
    dias_b = [bool(sched.shift_of("b", START + timedelta(days=i))) for i in range(14)]
    assert sum(dias_b) > 0
    assert not any(x and y for x, y in zip(dias_b, dias_b[1:]))
    assert "D04" not in _codes(validate(sched, emps, {}, PROFILE))


def test_gerador_resolve_sozinho_quando_nao_ha_turnos():
    emps = [Employee(f"e{i}", f"P{i}", "v") for i in range(4)] + [Employee("x", "X", "v", entry=h(8))]
    sched = generate(START, 7, emps, {}, [], PROFILE, time_limit_s=1, daily_minimums=[DailyMinimum(3)],
                     weekly_hours=40)
    assert set(sched.workdays) == {e.id for e in emps}
    assert all(w.work_min == 480 for w in sched.workdays.values())
    assert sched.workdays["x"].entry == h(8)
    alerts = validate(sched, emps, {}, replace(PROFILE, weekly_hours=40), daily_minimums=[DailyMinimum(3)])
    assert not (_codes(alerts) & (LEGAL | {"J02", "L01", "L02", "C04"}))


def test_d04_usa_saida_e_entrada_reais():
    wd = WorkDay(h(8), h(12), 120, 780)  # sai 23:00, volta 08:00: 9 h de descanso
    alerts = validate(_semana("e", wd, "TTFFFFF"), [Employee("e", "E", "v")], {}, replace(PROFILE, weekly_hours=60))
    d04 = [a for a in alerts if a.code == "D04"]
    assert len(d04) == 1 and "9h00" in d04[0].message and "23:00" in d04[0].message
