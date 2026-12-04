from datetime import date, timedelta

from escalas.generator import generate
from escalas.models import DailyMinimum, Employee, Shift
from escalas.rules import legal_profile
from escalas.staffing import people_needed, staffing_gap
from escalas.validator import validate

PROFILE = legal_profile(date(2026, 12, 16))
START = date(2026, 12, 21)  # segunda
LEGAL = {"J01", "D01", "D03", "D04"}
LOJA = {"M": Shift("M", "Manhã", 8 * 60, 16 * 60), "T": Shift("T", "Tarde", 12 * 60, 20 * 60)}


def _equipe(n):
    return [Employee(f"e{i}", f"Pessoa {i}", "vendedor") for i in range(n)]


def _por_dia(sched, emps, days):
    return [sum(1 for e in emps if sched.shift_of(e.id, START + timedelta(days=i))) for i in range(days)]


def _codes(alerts):
    return {a.code for a in alerts}


def test_sete_pessoas_minimo_cinco_exatamente_cinco_por_dia():
    emps = _equipe(7)
    mins = [DailyMinimum(5)]
    sched = generate(START, 14, emps, LOJA, [], PROFILE, time_limit_s=2, daily_minimums=mins)
    assert _por_dia(sched, emps, 14) == [5] * 14
    alerts = validate(sched, emps, LOJA, PROFILE, daily_minimums=mins)
    assert not (_codes(alerts) & (LEGAL | {"C04", "C05"}))


def test_dez_pessoas_minimo_cinco():
    emps = _equipe(10)
    mins = [DailyMinimum(5)]
    sched = generate(START, 14, emps, LOJA, [], PROFILE, time_limit_s=1, daily_minimums=mins)
    assert min(_por_dia(sched, emps, 14)) >= 5
    assert not (_codes(validate(sched, emps, LOJA, PROFILE, daily_minimums=mins)) & (LEGAL | {"C04"}))


def test_seis_pessoas_minimo_cinco_respeita_lei_e_espalha_deficit():
    emps = _equipe(6)
    mins = [DailyMinimum(5)]
    sched = generate(START, 14, emps, LOJA, [], PROFILE, time_limit_s=2, daily_minimums=mins)
    alerts = validate(sched, emps, LOJA, PROFILE, daily_minimums=mins)
    assert not (_codes(alerts) & LEGAL)
    por_dia = _por_dia(sched, emps, 14)
    assert min(por_dia) == 4  # nenhum dia com mais de 1 pessoa a menos
    assert sum(por_dia) == 6 * 5 * 2  # todos trabalham os 5 dias legais
    c04 = [a for a in alerts if a.code == "C04"]
    assert len(c04) == sum(1 for n in por_dia if n < 5) == 10
    assert all(a.level == "aviso" and a.reference == "Configuração do cliente" for a in c04)
    assert "faltam 1" in c04[0].message
    c05 = [a for a in alerts if a.code == "C05"]
    assert len(c05) == 1 and "mais 1 pessoa" in c05[0].message


def test_people_needed_e_staffing_gap():
    assert [people_needed(m, "5x2", PROFILE) for m in (3, 4, 5)] == [5, 6, 7]
    assert [people_needed(m, "6x2", PROFILE) for m in (3, 4, 5)] == [4, 6, 7]  # ceil(4m/3)
    assert [people_needed(m, "12x36", PROFILE, 12) for m in (1, 2, 3)] == [2, 4, 6]
    assert people_needed(0, "5x2", PROFILE) == 0
    assert staffing_gap(_equipe(7), 5, PROFILE) == 0
    assert staffing_gap(_equipe(6), 5, PROFILE) == 1
    assert staffing_gap(_equipe(3), 5, PROFILE) == 4
    assert staffing_gap(_equipe(10), 5, PROFILE) == 0
    # estilos misturados: 4 x 5x2 (20) + 2 x 6x2 (10,5) = 30,5 < 35 -> faltam 4,5 dias = 1 pessoa 5x2
    mix = _equipe(4) + [Employee(f"s{i}", "S", "vendedor", "6x2", i * 4) for i in range(2)]
    assert staffing_gap(mix, 5, PROFILE) == 1


def test_turno_preferido_atendido_e_automatico_quando_none():
    emps = _equipe(7)
    emps[0].preferred_shift = "T"
    emps[1].preferred_shift = "M"
    emps[2].preferred_shift = "T"
    mins = [DailyMinimum(5)]
    sched = generate(START, 14, emps, LOJA, [], PROFILE, time_limit_s=2, daily_minimums=mins)
    for e in emps[:3]:
        turnos = {sched.shift_of(e.id, START + timedelta(days=i)) for i in range(14)} - {None}
        assert turnos == {e.preferred_shift}
    # sem preferência: o solver escolhe e equilibra manhã e tarde
    for e in emps[3:]:
        turnos = [sched.shift_of(e.id, START + timedelta(days=i)) for i in range(14)]
        assert abs(turnos.count("M") - turnos.count("T")) <= 2
    assert _por_dia(sched, emps, 14) == [5] * 14


def test_mesmo_seed_mesma_escala_com_minimo_diario():
    emps = _equipe(6)
    emps[0].preferred_shift = "M"
    mins = [DailyMinimum(4), DailyMinimum(5, weekday=5)]
    a = generate(START, 14, emps, LOJA, [], PROFILE, time_limit_s=0.5, seed=3, daily_minimums=mins)
    b = generate(START, 14, emps, LOJA, [], PROFILE, time_limit_s=0.5, seed=3, daily_minimums=mins)
    assert a.cells == b.cells
