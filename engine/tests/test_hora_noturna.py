"""Hora noturna reduzida (CLT art. 73, § 1º): entre 22h e 5h a hora vale 52min30s."""
import json
from datetime import date, timedelta

from escalas import cli
from escalas.generator import generate
from escalas.models import Demand, Employee, Schedule, Shift, WorkDay
from escalas.rules import legal_profile
from escalas.validator import night_report, validate

START = date(2027, 1, 4)  # segunda
PROFILE = legal_profile(START)  # 42 h, 2 folgas
NOITE = Shift("N", "Noite", 22 * 60, 6 * 60)  # 8 h de relógio, 7 h noturnas = 9 h computadas
DIA = Shift("M", "Manhã", 8 * 60, 16 * 60)


def _sched(codes: str, emp="e1") -> Schedule:
    s = Schedule(START, len(codes))
    for i, c in enumerate(codes):
        s.cells[(emp, START + timedelta(days=i))] = None if c == "F" else c
    return s


def _codes(alerts):
    return {a.code for a in alerts}


def test_minutos_noturnos_do_turno_e_do_expediente():
    assert NOITE.night_min == 420 and NOITE.computed_x7 == 7 * 540
    assert DIA.night_min == 0 and DIA.computed_x7 == 7 * DIA.worked_min
    assert Shift("A", "", 4 * 60, 13 * 60, 60, 10 * 60).night_min == 60  # 04h–05h
    # intervalo sem horário: suposto fora da noite (conta o máximo); com horário, sai da noite
    assert Shift("P", "", 19 * 60, 7 * 60, 60).night_min == 420
    assert Shift("P", "", 19 * 60, 7 * 60, 60, 23 * 60).night_min == 360
    assert Shift("P", "", 19 * 60, 7 * 60, 60, 1 * 60).night_min == 360  # intervalo depois da meia-noite
    wd = WorkDay(21 * 60, 1 * 60 + 1440, 60, 480)  # 21h–01h, almoço 01h–02h, 02h–06h
    assert wd.night_min == 180 + 180
    assert Shift.from_workday(wd).night_min == wd.night_min
    assert WorkDay(8 * 60, 12 * 60, 60, 480).night_min == 0


def test_validador_j01_conta_hora_noturna():
    # 5 noites = 40 h de relógio, mas 45 h computadas: passa de 42 h
    alerts = validate(_sched("NNNNNFF"), [Employee("e1", "Ana", "caixa")], {"N": NOITE, "M": DIA}, PROFILE)
    j01 = [a for a in alerts if a.code == "J01"]
    assert j01 and "45 h" in j01[0].message and "hora noturna" in j01[0].message
    # mesmas 40 h de dia: sem J01 e sem N01
    alerts = validate(_sched("MMMMMFF"), [Employee("e1", "Ana", "caixa")], {"N": NOITE, "M": DIA}, PROFILE)
    assert alerts == []


def test_validador_limite_diario_conta_hora_noturna():
    longa = Shift("L", "Noite longa", 20 * 60, 6 * 60)  # 10 h de relógio, 11 h computadas
    alerts = validate(_sched("LFFFFFF"), [Employee("e1", "Ana", "caixa")], {"L": longa}, PROFILE)
    j02 = [a for a in alerts if a.code == "J02"]
    assert j02 and j02[0].level == "violacao" and "11h00" in j02[0].message
    dia = Shift("D", "Dia longo", 8 * 60, 18 * 60)  # 10 h de dia: no limite
    assert "J02" not in _codes(validate(_sched("DFFFFFF"), [Employee("e1", "Ana", "caixa")], {"D": dia}, PROFILE))


def test_n01_e_relatorio_de_adicional_noturno():
    emps = [Employee("e1", "Ana", "caixa")]
    sched = _sched("NNNNFFF")
    rep = night_report(sched, emps, {"N": NOITE})
    assert len(rep) == 1
    nw = rep[0]
    assert (nw.week_start, nw.clock_min, nw.computed_min, nw.premium_min) == (START, 1680, 1920, 384)
    alerts = validate(sched, emps, {"N": NOITE}, PROFILE)
    n01 = [a for a in alerts if a.code == "N01"]
    assert len(n01) == 1 and n01[0].level == "aviso" and n01[0].employee_id == "e1"
    assert _codes(alerts) == {"N01"}  # 4 noites = 36 h computadas: dentro da lei, só informação


def test_gerador_limita_noites_pela_hora_computada():
    emps = [Employee(f"p{i}", f"P{i}", "vigia") for i in range(3)]
    demands = [Demand("N", "vigia", 3)]  # pede todos todo dia: o teto semanal decide
    sched = generate(START, 14, emps, {"N": NOITE}, demands, PROFILE, time_limit_s=3)
    for e in emps:
        for w in range(2):
            noites = sum(1 for k in range(7) if sched.shift_of(e.id, START + timedelta(days=7 * w + k)))
            assert noites == 4  # 5 noites seriam 45 h computadas (> 42 h); 4 = 36 h
    alerts = validate(sched, emps, {"N": NOITE}, PROFILE, demands)
    assert "J01" not in _codes(alerts) and "N01" in _codes(alerts)
    # o mesmo de dia continua com 5 dias
    sched = generate(START, 14, emps, {"M": DIA}, [Demand("M", "vigia", 3)], PROFILE, time_limit_s=3)
    assert all(sum(1 for k in range(7) if sched.shift_of(e.id, START + timedelta(days=k))) == 5 for e in emps)


def test_gerador_expediente_noturno_conta_hora_reduzida():
    emps = [Employee("p0", "Ana", "vigia")]
    wd = WorkDay(21 * 60, 1 * 60 + 1440, 60, 480)  # 8 h, 6 h noturnas: ~8h51 computadas por dia
    sched = generate(START, 7, emps, {}, [], PROFILE, time_limit_s=2, workdays={"p0": wd},
                     daily_minimums=None)
    dias = sum(1 for k in range(7) if sched.shift_of("p0", START + timedelta(days=k)))
    assert dias <= 4  # 5 dias = 44h17 computadas
    assert "J01" not in _codes(validate(sched, emps, {}, PROFILE))


def test_cli_devolve_night_work_e_aceita_break_start():
    req = {
        "schedule": {"start": "2027-01-04", "days": 7, "cells": [
            {"employee_id": "e1", "date": f"2027-01-0{4 + k}", "shift_id": "P"} for k in range(3)]},
        "employees": [{"id": "e1", "name": "Ana"}],
        "shifts": [{"id": "P", "start": "19:00", "end": "07:00", "break_min": 60, "break_start": "23:00"}],
        "profile": {"mode": "fixed", "on": "2027-01-04"},
    }
    out, code = cli.run("validate", json.dumps(req))
    assert code == 0
    assert out["night_work"] == [{"employee_id": "e1", "week_start": "2027-01-04", "clock_min": 1080,
                                  "computed_min": 1234, "premium_min": 247}]
    assert any(a["code"] == "N01" for a in out["alerts"])
    # sem noite: lista vazia
    req["shifts"] = [{"id": "P", "start": "08:00", "end": "16:00"}]
    out, _ = cli.run("validate", json.dumps(req))
    assert out["night_work"] == [] and not any(a["code"] == "N01" for a in out["alerts"])
