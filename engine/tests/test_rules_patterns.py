from datetime import date

from escalas.patterns import cycle_for, works_on
from escalas.rules import legal_profile, min_rest_days_in_month


def test_troca_automatica_42_para_40():
    assert legal_profile(date(2026, 12, 15)).weekly_hours == 44
    assert legal_profile(date(2026, 12, 16)).weekly_hours == 42
    assert legal_profile(date(2026, 12, 16)).weekly_rest_days == 2
    assert legal_profile(date(2027, 12, 15)).weekly_hours == 42
    assert legal_profile(date(2027, 12, 16)).weekly_hours == 40
    assert legal_profile(date(2027, 12, 16)).divisor == 200


def test_folgas_minimas_no_mes():
    assert min_rest_days_in_month(30) == 9
    assert min_rest_days_in_month(28) == 8
    assert min_rest_days_in_month(31) == 9


def test_ciclo_12x36_alterna_dias():
    cycle = cycle_for("12x36")
    start = date(2026, 12, 14)
    dias = [works_on(cycle, 0, start, date(2026, 12, 14 + i)) for i in range(4)]
    assert dias == [True, False, True, False]


def test_ciclo_personalizado_invalido():
    import pytest

    with pytest.raises(ValueError):
        cycle_for("custom", "TTXF")
