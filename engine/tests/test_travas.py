"""Travas por pessoa e dia (Lock): respeitadas dentro do gerador, com expediente diferente só naquele dia."""
from datetime import date, timedelta

from escalas.cli import run
from escalas.generator import generate
from escalas.models import DailyMinimum, Employee, Lock, Schedule, Shift, WorkDay, workday_shift_id
from escalas.rules import legal_profile, legal_profile_timeline
from escalas.validator import validate

import json

PROFILE = legal_profile(date(2026, 12, 16))  # 42 h, 2 folgas
START = date(2026, 12, 21)  # segunda
LEGAL = {"J01", "D01", "D02", "D03", "D04", "J02"}
LOJA = {"M": Shift("M", "Manhã", 8 * 60, 16 * 60), "T": Shift("T", "Tarde", 12 * 60, 20 * 60)}


def _equipe(n, **kw):
    return [Employee(f"p{i}", f"P{i}", "equipe", entry=8 * 60, lunch_start=12 * 60, lunch_min=60, **kw)
            for i in range(n)]


def _dia(i, start=START):
    return start + timedelta(days=i)


def _por_dia(sched, emps, days, start=START):
    return [sum(1 for e in emps if sched.shift_of(e.id, _dia(i, start))) for i in range(days)]


def _codes(alerts):
    return {a.code for a in alerts}


def test_folgas_travadas_entram_no_minimo_diario():
    """Antes a trava era aplicada depois de gerar e o dia travado ficava abaixo do mínimo."""
    emps = _equipe(7)
    mins = [DailyMinimum(5)]
    locks = [Lock("p0", _dia(0), "off"), Lock("p1", _dia(0), "off"), Lock("p2", _dia(3), "work"),
             Lock("p2", _dia(4), "work"), Lock("p3", _dia(6), "off")]
    sched = generate(START, 7, emps, {}, [], PROFILE, time_limit_s=3, daily_minimums=mins, locks=locks)
    assert sched.status in {"ótima", "boa"}
    assert not sched.shift_of("p0", _dia(0)) and not sched.shift_of("p1", _dia(0))
    assert not sched.shift_of("p3", _dia(6))
    assert sched.shift_of("p2", _dia(3)) and sched.shift_of("p2", _dia(4))
    assert min(_por_dia(sched, emps, 7)) >= 5  # o mínimo foi recalculado com as travas
    alerts = validate(sched, emps, {}, PROFILE, daily_minimums=mins)
    assert not (_codes(alerts) & (LEGAL | {"C04"}))
    for e in emps:  # folgas recalculadas: todo mundo continua com 5 dias e 2 folgas
        assert sum(1 for i in range(7) if sched.shift_of(e.id, _dia(i))) == 5


def test_horario_do_dia_vale_no_descanso_de_11h():
    """Terça travada com entrada 14:00 (saída 23:24): quarta às 08:00 daria só 8h36 de descanso."""
    emps = _equipe(7)
    mins = [DailyMinimum(4)]
    lock = Lock("p0", _dia(1), "work", entry=14 * 60)
    sched = generate(START, 7, emps, {}, [], PROFILE, time_limit_s=3, daily_minimums=mins, locks=[lock])
    wd = sched.day_workdays[("p0", _dia(1))]
    assert (wd.entry, wd.lunch_start, wd.lunch_min, wd.work_min) == (14 * 60, 18 * 60, 60, 504)  # almoço anda junto
    assert sched.workdays["p0"].entry == 8 * 60
    assert sched.shift_of("p0", _dia(1)) == workday_shift_id("p0")
    assert not sched.shift_of("p0", _dia(2))  # quarta de folga por causa do descanso entre jornadas
    alerts = validate(sched, emps, {}, PROFILE, daily_minimums=mins)
    assert not (_codes(alerts) & (LEGAL | {"C04"}))


def test_travas_impossiveis_viram_parcial_com_motivo():
    emps = _equipe(6)
    locks = [Lock("p0", _dia(i), "work") for i in range(7)]  # 7 dias no 5x2: duas travas não cabem
    sched = generate(START, 7, emps, {}, [], PROFILE, time_limit_s=2, daily_minimums=[DailyMinimum(3)], locks=locks)
    assert sched.status == "parcial"
    assert "2 trava(s)" in sched.status_reason and "P0" in sched.status_reason
    assert sum(1 for i in range(7) if sched.shift_of("p0", _dia(i))) == 5  # as outras 5 travas valem
    assert not (_codes(validate(sched, emps, {}, PROFILE)) & LEGAL)


def test_trava_de_descanso_impossivel_quebra_so_a_trava_e_nao_a_lei():
    emps = _equipe(4)
    locks = [Lock("p0", _dia(1), "work", entry=15 * 60), Lock("p0", _dia(2), "work")]  # 15:00 e depois 08:00
    sched = generate(START, 7, emps, {}, [], PROFILE, time_limit_s=2, locks=locks)
    assert sched.status == "parcial" and "1 trava(s)" in sched.status_reason
    assert not (_codes(validate(sched, emps, {}, PROFILE)) & LEGAL)


def test_trava_trabalha_em_dia_de_ferias_vira_parcial():
    emps = _equipe(3)
    emps[0].unavailable = frozenset({_dia(2)})
    sched = generate(START, 7, emps, {}, [], PROFILE, time_limit_s=1, locks=[Lock("p0", _dia(2), "work")])
    assert sched.status == "parcial" and "23/12" in sched.status_reason
    assert not sched.shift_of("p0", _dia(2))


def test_trava_vale_mais_que_o_ciclo_fixo_e_turno_travado():
    emps = [Employee("c", "Ciclo", "equipe", "6x2"), Employee("f", "Flex", "equipe")]
    # 6x2 com offset 0: trabalha seg-sáb (dias 0-5) e folga dom/seg seguinte (6, 7)
    locks = [Lock("c", _dia(2), "off"), Lock("c", _dia(6), "work", shift_id="T"), Lock("f", _dia(0), "work", shift_id="T")]
    sched = generate(START, 8, emps, LOJA, [], PROFILE, time_limit_s=2, locks=locks)
    assert sched.status in {"ótima", "boa"}
    assert sched.shift_of("c", _dia(2)) is None
    assert sched.shift_of("c", _dia(6)) == "T"
    assert sched.shift_of("c", _dia(1)) is not None and sched.shift_of("c", _dia(7)) is None  # resto do ciclo
    assert sched.shift_of("f", _dia(0)) == "T"


def test_trava_com_horario_para_quem_trabalha_em_turnos_e_erro_claro():
    emps = [Employee("f", "Flex", "equipe")]
    try:
        generate(START, 7, emps, LOJA, [], PROFILE, time_limit_s=1, locks=[Lock("f", _dia(0), "work", entry=600)])
    except ValueError as e:
        assert "shift_id" in str(e)
    else:
        raise AssertionError("esperava ValueError")


def test_validador_usa_o_horario_de_cada_dia():
    emp = Employee("e1", "Ana", "caixa")
    base = WorkDay(8 * 60, 12 * 60, 60, 504)
    s = Schedule(START, 3, workdays={"e1": base})
    for i in range(3):
        s.cells[("e1", _dia(i))] = workday_shift_id("e1")
    assert "D04" not in _codes(validate(s, [emp], {}, PROFILE))
    s.day_workdays[("e1", _dia(0))] = WorkDay(14 * 60, 18 * 60, 60, 504)  # sai 23:24, volta 08:00
    alerts = validate(s, [emp], {}, PROFILE)
    d04 = [a for a in alerts if a.code == "D04"]
    assert len(d04) == 1 and d04[0].day == _dia(1) and "23:24" in d04[0].message
    # almoço de 3 h só naquele dia: L01 nesse dia
    s.day_workdays[("e1", _dia(2))] = WorkDay(8 * 60, 12 * 60, 180, 504)
    l01 = [a for a in validate(s, [emp], {}, PROFILE) if a.code == "L01"]
    assert len(l01) == 1 and l01[0].day == _dia(2)


def test_historico_com_horario_do_dia():
    emps = _equipe(3)
    hist = Schedule(START - timedelta(days=7), 7, workdays={e.id: WorkDay(8 * 60, 12 * 60, 60, 504) for e in emps})
    for e in emps:
        for i in range(7):
            hist.cells[(e.id, hist.start + timedelta(days=i))] = workday_shift_id(e.id) if i in (4, 5, 6) and e.id == "p0" else None
    hist.day_workdays[("p0", START - timedelta(days=1))] = WorkDay(14 * 60, 18 * 60, 60, 504)  # domingo até 23:24
    sched = generate(START, 7, emps, {}, [], PROFILE, time_limit_s=2, daily_minimums=[DailyMinimum(3)], history=hist)
    assert not sched.shift_of("p0", START)  # segunda 08:00 daria 8h36 de descanso
    assert "D04" not in _codes(validate(sched, emps, {}, PROFILE, history=hist))


def test_cli_envia_travas_e_devolve_expediente_do_dia():
    req = {
        "start": "2026-12-14", "days": 7, "time_limit_s": 2, "seed": 1,
        "employees": [{"id": f"p{i}", "name": f"P{i}", "entry": "08:00", "lunch_start": "12:00", "lunch_min": 60}
                      for i in range(6)],
        "daily_minimums": [{"minimum": 4}], "weekly_hours": 42,
        "locks": [{"employee_id": "p0", "date": "2026-12-15", "type": "work", "entry": "10:00", "lunch_min": 90},
                  {"employee_id": "p1", "date": "2026-12-15", "type": "off"}],
    }
    out, code = run("generate", json.dumps(req))
    assert code == 0 and out["ok"], out
    s = out["schedule"]
    cell = {(c["employee_id"], c["date"]): c["shift_id"] for c in s["cells"]}
    assert cell[("p0", "2026-12-15")] and cell[("p1", "2026-12-15")] is None
    assert s["day_workdays"] == [{"employee_id": "p0", "date": "2026-12-15", "entry": 600, "lunch_start": 840,
                                  "lunch_min": 90, "work_min": 504, "exit": 1194}]
    # o validate aceita o expediente do dia dentro de schedule
    v, code = run("validate", json.dumps({"schedule": s, "employees": req["employees"],
                                          "daily_minimums": req["daily_minimums"]}))
    assert code == 0 and not ({a["code"] for a in v["alerts"]} & LEGAL)


def test_cli_travas_invalidas():
    base = {"start": "2026-12-14", "days": 7, "employees": [{"id": "p0"}]}
    for lock, trecho in [({"employee_id": "p0", "date": "2026-12-14", "type": "talvez"}, "type"),
                         ({"employee_id": "x", "date": "2026-12-14", "type": "off"}, "'x'"),
                         ({"employee_id": "p0", "date": "2026-12-14", "type": "off", "entry": "08:00"}, "folga")]:
        out, code = run("generate", json.dumps({**base, "locks": [lock]}))
        assert code == 1 and out["error"]["type"] == "entrada_invalida" and trecho in out["error"]["message"]
    dup = [{"employee_id": "p0", "date": "2026-12-14", "type": "off"}] * 2
    out, code = run("generate", json.dumps({**base, "locks": dup}))
    assert code == 1 and "já existe" in out["error"]["message"]


def test_mes_com_travas_respeita_tudo():
    emps = _equipe(20)
    start = date(2027, 1, 4)
    mins = [DailyMinimum(12)]
    locks = [Lock(f"p{i}", start + timedelta(days=(3 * i) % 28), "off") for i in range(20)]
    locks += [Lock(f"p{i}", start + timedelta(days=(3 * i + 1) % 28), "work", entry=10 * 60) for i in range(0, 20, 2)]
    prof = legal_profile_timeline()
    sched = generate(start, 28, emps, {}, [], prof, time_limit_s=6, daily_minimums=mins, locks=locks)
    assert sched.status in {"ótima", "boa"}
    for lk in locks:
        worked = bool(sched.shift_of(lk.employee_id, lk.day))
        assert worked == (lk.kind == "work")
        if lk.entry is not None:
            assert sched.day_workdays[(lk.employee_id, lk.day)].entry == lk.entry
    assert min(_por_dia(sched, emps, 28, start)) >= 12
    assert not (_codes(validate(sched, emps, {}, prof, daily_minimums=mins)) & (LEGAL | {"C04"}))
