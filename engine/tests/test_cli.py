"""CLI JSON (escalas.cli): generate e validate."""
import json
import subprocess
import sys
from pathlib import Path

from escalas import cli

ENGINE = Path(__file__).resolve().parent.parent


def _req(**extra):
    base = {
        "start": "2026-12-14", "days": 7, "time_limit_s": 2,
        "employees": [{"id": "p0", "name": "Ana"}, {"id": "p1", "name": "Bruno", "entry": "08:00", "lunch_min": 60},
                      {"id": "p2", "name": "Carla"}],
        "daily_minimums": [{"minimum": 2}], "weekly_hours": 42,
    }
    base.update(extra)
    return base


def _run(cmd, req):
    out, code = cli.run(cmd, json.dumps(req))
    return out, code


def _por_pessoa(sched):
    cells = {}
    for c in sched["cells"]:
        cells.setdefault(c["employee_id"], {})[c["date"]] = c["shift_id"]
    return cells


def test_generate_devolve_escala_status_e_alertas():
    out, code = _run("generate", _req())
    assert code == 0 and out["ok"] is True
    s = out["schedule"]
    assert s["start"] == "2026-12-14" and s["days"] == 7 and len(s["cells"]) == 21
    assert s["status"] in {"ótima", "boa", "parcial", "sem solução"} and s["status_reason"]
    assert set(s["workdays"]) == {"p0", "p1", "p2"}
    assert s["workdays"]["p1"]["entry"] == 480 and s["workdays"]["p1"]["lunch_min"] == 60
    assert s["workdays"]["p0"]["work_min"] == 504  # 42 h em 5 dias
    assert isinstance(out["alerts"], list)
    for p, dias in _por_pessoa(s).items():
        assert sum(1 for v in dias.values() if v) <= 5


def test_generate_e_deterministico():
    a, _ = _run("generate", _req(seed=3))
    b, _ = _run("generate", _req(seed=3))
    assert a["schedule"] == b["schedule"]


def test_indisponivel_vira_folga():
    req = _req()
    req["employees"][0]["unavailable"] = ["2026-12-15"]
    out, _ = _run("generate", req)
    assert _por_pessoa(out["schedule"])["p0"]["2026-12-15"] is None


def test_semana_que_cruza_16_12_segue_44h():
    # 6 dias de 8 h = 48 h > 44 h: na semana 14-20/12/2026 (perfil de 44 h) o J01 aparece com 8h12 x 6 = 49h12,
    # mas 6 dias de 7h20 = 44 h exatos não passam de 44 h (e passariam de 42 h na semana seguinte)
    sched = {"start": "2026-12-14", "days": 7, "cells": [], "workdays": {
        "p0": {"entry": 480, "lunch_start": 720, "lunch_min": 60, "work_min": 440}}}
    for i in range(7):
        sched["cells"].append({"employee_id": "p0", "date": f"2026-12-{14 + i}", "shift_id": "x" if i < 6 else None})
    base = {"schedule": sched, "employees": [{"id": "p0", "name": "Ana"}]}
    out, code = _run("validate", base)
    assert code == 0 and "J01" not in {a["code"] for a in out["alerts"]}
    semana2 = json.loads(json.dumps(base))
    semana2["schedule"]["start"] = "2026-12-21"
    for i, c in enumerate(semana2["schedule"]["cells"]):
        c["date"] = f"2026-12-{21 + i}"
    out2, _ = _run("validate", semana2)
    assert "J01" in {a["code"] for a in out2["alerts"]}  # a partir de 21/12 vale 42 h


def test_validate_com_perfil_fixo():
    sched = {"start": "2026-12-21", "days": 7, "workdays": {"p0": {"entry": 480, "lunch_start": 720, "lunch_min": 60, "work_min": 440}},
             "cells": [{"employee_id": "p0", "date": f"2026-12-{21 + i}", "shift_id": "x" if i < 6 else None} for i in range(7)]}
    req = {"schedule": sched, "employees": [{"id": "p0"}], "profile": {"mode": "fixed", "weekly_hours": 44, "weekly_rest_days": 1}}
    out, _ = _run("validate", req)
    assert "J01" not in {a["code"] for a in out["alerts"]}


def test_historico_e_aceito():
    hist = {"start": "2026-12-07", "days": 7, "cells": [{"employee_id": "p0", "date": f"2026-12-{7 + i:02d}", "shift_id": "x"} for i in range(7)]}
    out, code = _run("generate", _req(history=hist))
    assert code == 0 and out["ok"]
    assert _por_pessoa(out["schedule"])["p0"]["2026-12-14"] is None  # já tinha 7 dias seguidos


def test_erros_viram_json():
    out, code = cli.run("generate", "{nao e json")
    assert code == 1 and out["ok"] is False and out["error"]["type"] == "entrada_invalida"
    out, code = _run("generate", {"days": 7})
    assert code == 1 and "start" in out["error"]["message"]
    out, code = _run("generate", _req(profile={"mode": "xis"}))
    assert code == 1 and out["error"]["type"] == "entrada_invalida"
    out, code = cli.run("foo", "{}")
    assert code == 1 and out["ok"] is False


def test_processo_python_m_escalas_cli():
    p = subprocess.run([sys.executable, "-m", "escalas.cli", "generate"], input=json.dumps(_req()),
                       capture_output=True, text=True, encoding="utf-8", cwd=ENGINE, timeout=120)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)
    assert out["ok"] and out["schedule"]["status"]
    bad = subprocess.run([sys.executable, "-m", "escalas.cli", "generate"], input="x",
                         capture_output=True, text=True, encoding="utf-8", cwd=ENGINE, timeout=60)
    assert bad.returncode == 1 and json.loads(bad.stdout)["ok"] is False
