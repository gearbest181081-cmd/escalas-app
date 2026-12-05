"""Velocidade do gerador em equipe grande (20 pessoas, mês) e reprodutibilidade da busca local paralela."""
import time
from datetime import date, timedelta

from escalas import generator
from escalas.generator import generate
from escalas.models import DailyMinimum, Employee
from escalas.rules import legal_profile_timeline
from escalas.validator import validate

PROFILE = legal_profile_timeline()
START = date(2027, 1, 4)  # segunda
LEGAL = {"J01", "D01", "D02", "D03", "D04", "J02"}


def _equipe(n):
    return [Employee(f"p{i}", f"P{i}", "equipe") for i in range(n)]


def test_20_pessoas_28_dias_rapido_e_com_o_minimo():
    """Antes: ~15 s nesta máquina de testes (~30 s no computador do cliente) com time_limit_s=10."""
    emps = _equipe(20)
    mins = [DailyMinimum(14)]
    t = time.perf_counter()
    sched = generate(START, 28, emps, {}, [], PROFILE, time_limit_s=10, daily_minimums=mins)
    elapsed = time.perf_counter() - t
    assert elapsed < 10, elapsed
    assert sched.status in {"ótima", "boa"}
    por_dia = [sum(1 for e in emps if sched.shift_of(e.id, START + timedelta(days=i))) for i in range(28)]
    assert min(por_dia) == 14
    assert not ({a.code for a in validate(sched, emps, {}, PROFILE, daily_minimums=mins)} & (LEGAL | {"C04", "C05"}))
    for e in emps:  # 5x2 fecha os 5 dias de cada semana
        for w in range(4):
            assert sum(1 for k in range(7) if sched.shift_of(e.id, START + timedelta(days=7 * w + k))) == 5


def test_busca_local_e_reprodutivel_com_varios_fios(monkeypatch):
    calls = {"lns": 0}
    real = generator._lns

    def spy(*a, **k):
        calls["lns"] += 1
        return real(*a, **k)

    monkeypatch.setattr(generator, "_lns", spy)
    emps = _equipe(16)
    mins = [DailyMinimum(11)]
    a = generate(START, 14, emps, {}, [], PROFILE, time_limit_s=3, seed=5, daily_minimums=mins)
    b = generate(START, 14, emps, {}, [], PROFILE, time_limit_s=3, seed=5, daily_minimums=mins)
    assert calls["lns"] == 2  # o problema é grande o bastante para usar a busca local
    assert a.cells == b.cells and a.status == b.status
