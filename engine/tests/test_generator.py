from datetime import date, timedelta

import pytest

from escalas.generator import generate
from escalas.models import Demand, Employee, Shift
from escalas.patterns import works_on
from escalas.rules import legal_profile
from escalas.validator import validate

PROFILE = legal_profile(date(2026, 12, 16))
START = date(2026, 12, 21)  # segunda
LEGAL = {"J01", "D01", "D03", "D04"}
LOJA = {"M": Shift("M", "Manhã", 8 * 60, 16 * 60), "T": Shift("T", "Tarde", 12 * 60, 20 * 60)}


def _loja(n=6):
    return [Employee(f"e{i}", f"Pessoa {i}", "vendedor") for i in range(n)]


def _codes(alerts):
    return {a.code for a in alerts}


def test_loja_5x2_quatro_semanas_sem_alertas_legais():
    emps = _loja()
    demands = [Demand("M", "vendedor", 2), Demand("T", "vendedor", 2)]
    sched = generate(START, 28, emps, LOJA, demands, PROFILE, time_limit_s=1)
    alerts = validate(sched, emps, LOJA, PROFILE, demands)
    assert not (_codes(alerts) & LEGAL)
    assert "C01" not in _codes(alerts)
    for e in emps:  # 5x2: no máximo 5 dias por semana
        for w in range(4):
            assert sum(1 for k in range(7) if sched.shift_of(e.id, START + timedelta(days=7 * w + k))) <= 5


def test_12x36_quatro_pessoas_cobrem_posto_24h():
    shifts = {"D": Shift("D", "Diurno", 7 * 60, 19 * 60), "N": Shift("N", "Noturno", 19 * 60, 7 * 60)}
    emps = [
        Employee("a", "A", "vigia", "12x36", 0, ("D",)),
        Employee("b", "B", "vigia", "12x36", 1, ("D",)),
        Employee("c", "C", "vigia", "12x36", 0, ("N",)),
        Employee("d", "D", "vigia", "12x36", 1, ("N",)),
    ]
    demands = [Demand("D", "vigia", 1), Demand("N", "vigia", 1)]
    sched = generate(START, 28, emps, shifts, demands, PROFILE, time_limit_s=2)
    alerts = validate(sched, emps, shifts, PROFILE, demands)
    assert "C01" not in _codes(alerts)
    assert "D04" not in _codes(alerts)
    for e in emps:  # dias seguem o ciclo, o solver não mexe
        for i in range(28):
            d = START + timedelta(days=i)
            assert (sched.shift_of(e.id, d) is not None) == works_on("TF", e.cycle_offset, START, d)
    # 12x36 passa de 42 h em semanas com 4 plantões: o gerador não esconde, o validador alerta
    assert "J01" in _codes(alerts)


def test_folga_pedida_e_atendida_quando_viavel():
    pedidos = {START + timedelta(days=2), START + timedelta(days=10)}
    emps = _loja()
    emps[0].requested_off = frozenset(pedidos)
    emps[3].requested_off = frozenset({START + timedelta(days=5)})
    demands = [Demand("M", "vendedor", 2), Demand("T", "vendedor", 2)]
    sched = generate(START, 14, emps, LOJA, demands, PROFILE, time_limit_s=2)
    for d in pedidos:
        assert sched.shift_of("e0", d) is None
    assert sched.shift_of("e3", START + timedelta(days=5)) is None
    assert not (_codes(validate(sched, emps, LOJA, PROFILE, demands)) & (LEGAL | {"C01"}))


def test_mesmo_seed_mesma_escala():
    emps = _loja()
    demands = [Demand("M", "vendedor", 2), Demand("T", "vendedor", 2), Demand("M", "vendedor", 3, weekday=5)]
    a = generate(START, 14, emps, LOJA, demands, PROFILE, time_limit_s=0.5, seed=7)
    b = generate(START, 14, emps, LOJA, demands, PROFILE, time_limit_s=0.5, seed=7)
    assert a.cells == b.cells


def test_demanda_impossivel_nao_viola_a_lei_e_gera_c01():
    emps = _loja(2)
    demands = [Demand("M", "vendedor", 3)]
    sched = generate(START, 14, emps, LOJA, demands, PROFILE, time_limit_s=0.5)
    alerts = validate(sched, emps, LOJA, PROFILE, demands)
    assert not (_codes(alerts) & LEGAL)
    assert "C01" in _codes(alerts)
    # mesmo faltando gente, cada um trabalha o máximo legal (5 dias por semana)
    assert sum(1 for v in sched.cells.values() if v) == 2 * 10


def test_hora_extra_fica_para_proxima_versao():
    with pytest.raises(NotImplementedError):
        generate(START, 7, _loja(1), LOJA, [], PROFILE, allow_overtime=True)
