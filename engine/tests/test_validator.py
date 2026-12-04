from datetime import date, timedelta

from escalas.models import Employee, Schedule, Shift
from escalas.rules import legal_profile
from escalas.validator import validate

SHIFTS = {"M": Shift("M", "Manhã", 8 * 60, 16 * 60), "T": Shift("T", "Tarde", 12 * 60, 20 * 60), "N": Shift("N", "Noite", 22 * 60, 6 * 60)}
START = date(2026, 12, 14)  # segunda


def _schedule(codes: str, emp="e1") -> Schedule:
    s = Schedule(START, 7)
    for i, c in enumerate(codes):
        s.cells[(emp, START + timedelta(days=i))] = None if c == "F" else c
    return s


def test_semana_dentro_da_lei_sem_alertas():
    alerts = validate(_schedule("MMMMMFF"), [Employee("e1", "Ana", "caixa")], SHIFTS, legal_profile(date(2026, 12, 16)))
    assert alerts == []


def test_48_horas_e_uma_folga_geram_j01_e_d01():
    alerts = validate(_schedule("MMMMMMF"), [Employee("e1", "Fábio", "caixa")], SHIFTS, legal_profile(date(2026, 12, 16)))
    assert {a.code for a in alerts} >= {"J01", "D01"}
    assert all(a.level == "violacao" for a in alerts if a.code in {"J01", "D01"})


def test_descanso_menor_que_11h_gera_d04():
    # noite (22h às 6h) seguida de tarde (12h) no dia seguinte: descanso de 6h
    alerts = validate(_schedule("NTFFFFF"), [Employee("e1", "Ana", "caixa")], SHIFTS, legal_profile(date(2026, 12, 16)))
    assert any(a.code == "D04" for a in alerts)


def test_norma_coletiva_dispensa_d01_semanal():
    profile = legal_profile(date(2026, 12, 16))
    profile = type(profile)(**{**profile.__dict__, "collective_agreement": True})
    alerts = validate(_schedule("MMMMMMF"), [Employee("e1", "Fábio", "caixa")], SHIFTS, profile)
    assert all(a.code != "D01" for a in alerts)
