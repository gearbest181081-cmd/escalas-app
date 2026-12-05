"""CLI JSON do motor: ``python -m escalas.cli generate|validate``.

Lê um JSON do stdin e escreve um JSON no stdout (UTF-8). Contrato em ``docs/contrato-motor.md``.
Sucesso: ``{"ok": true, ...}`` e código de saída 0. Erro: ``{"ok": false, "error": {...}}`` e código 1.
"""
from __future__ import annotations

import json
import sys
from dataclasses import fields, replace
from datetime import date, timedelta
from typing import Any

from .generator import generate
from .models import LOCK_OFF, LOCK_WORK, DailyMinimum, Demand, Employee, Lock, Schedule, Shift, WorkDay
from .rules import LegalProfile, ProfileLike, legal_profile, legal_profile_timeline
from .validator import Alert, NightWeek, night_report, validate


class InputError(ValueError):
    """Entrada JSON inválida (mensagem em português)."""


# ---------- conversões de entrada ----------

def _date(v: Any, campo: str) -> date:
    try:
        return date.fromisoformat(str(v))
    except ValueError:
        raise InputError(f"{campo}: data inválida {v!r} (use AAAA-MM-DD).") from None


def _minutes(v: Any, campo: str) -> int | None:
    """Minutos desde 00:00: aceita inteiro ou texto "HH:MM"; None passa direto."""
    if v is None:
        return None
    if isinstance(v, bool):
        raise InputError(f"{campo}: horário inválido {v!r}.")
    if isinstance(v, int):
        return v
    if isinstance(v, str) and len(v.split(":")) == 2:
        try:
            h, m = (int(p) for p in v.split(":"))
            return h * 60 + m
        except ValueError:
            pass
    raise InputError(f"{campo}: horário inválido {v!r} (use minutos ou \"HH:MM\").")


def _need(obj: dict, key: str, ctx: str) -> Any:
    if key not in obj:
        raise InputError(f"{ctx}: falta o campo {key!r}.")
    return obj[key]


def parse_employee(o: dict, i: int) -> Employee:
    ctx = f"employees[{i}]"
    return Employee(
        id=str(_need(o, "id", ctx)), name=str(o.get("name", o["id"])), role=str(o.get("role", "equipe")),
        pattern=str(o.get("pattern", "5x2")), cycle_offset=int(o.get("cycle_offset", 0)),
        allowed_shifts=tuple(o.get("allowed_shifts", ())),
        unavailable=frozenset(_date(d, f"{ctx}.unavailable") for d in o.get("unavailable", ())),
        requested_off=frozenset(_date(d, f"{ctx}.requested_off") for d in o.get("requested_off", ())),
        custom_cycle=o.get("custom_cycle"), preferred_shift=o.get("preferred_shift"),
        entry=_minutes(o.get("entry"), f"{ctx}.entry"),
        lunch_start=_minutes(o.get("lunch_start"), f"{ctx}.lunch_start"),
        lunch_min=o.get("lunch_min"),
    )


def parse_shift(o: dict, i: int) -> Shift:
    ctx = f"shifts[{i}]"
    return Shift(str(_need(o, "id", ctx)), str(o.get("name", o["id"])),
                 _minutes(_need(o, "start", ctx), ctx + ".start"), _minutes(_need(o, "end", ctx), ctx + ".end"),
                 int(o.get("break_min", 0)), _minutes(o.get("break_start"), ctx + ".break_start"))


def parse_demand(o: dict, i: int) -> Demand:
    ctx = f"demands[{i}]"
    return Demand(str(_need(o, "shift_id", ctx)), str(_need(o, "role", ctx)), int(_need(o, "minimum", ctx)),
                  o.get("weekday"), _date(o["on"], ctx + ".on") if o.get("on") else None)


def parse_daily_minimum(o: dict, i: int) -> DailyMinimum:
    ctx = f"daily_minimums[{i}]"
    return DailyMinimum(int(_need(o, "minimum", ctx)), o.get("role"), o.get("weekday"),
                        _date(o["on"], ctx + ".on") if o.get("on") else None)


def parse_workday(o: dict, ctx: str) -> WorkDay:
    return WorkDay(_minutes(_need(o, "entry", ctx), ctx + ".entry"),
                   _minutes(_need(o, "lunch_start", ctx), ctx + ".lunch_start"),
                   int(_need(o, "lunch_min", ctx)), int(_need(o, "work_min", ctx)))


def parse_workdays(o: dict | None, ctx: str) -> dict[str, WorkDay] | None:
    if o is None:
        return None
    return {str(k): parse_workday(v, f"{ctx}.{k}") for k, v in o.items()}


def parse_day_workdays(items: Any, ctx: str) -> dict[tuple[str, date], WorkDay]:
    out = {}
    for j, o in enumerate(items or ()):
        c = f"{ctx}[{j}]"
        out[(str(_need(o, "employee_id", c)), _date(_need(o, "date", c), c + ".date"))] = parse_workday(o, c)
    return out


_LOCK_TYPES = (LOCK_WORK, LOCK_OFF)


def parse_lock(o: dict, i: int) -> Lock:
    ctx = f"locks[{i}]"
    kind = str(_need(o, "type", ctx))
    if kind not in _LOCK_TYPES:
        raise InputError(f"{ctx}.type inválido {kind!r} (use \"work\" ou \"off\").")
    lunch_min = o.get("lunch_min")
    if lunch_min is not None and (isinstance(lunch_min, bool) or not isinstance(lunch_min, int) or lunch_min < 0):
        raise InputError(f"{ctx}.lunch_min inválido {lunch_min!r} (minutos, inteiro >= 0).")
    lock = Lock(str(_need(o, "employee_id", ctx)), _date(_need(o, "date", ctx), ctx + ".date"), kind,
                entry=_minutes(o.get("entry"), ctx + ".entry"),
                lunch_start=_minutes(o.get("lunch_start"), ctx + ".lunch_start"),
                lunch_min=lunch_min, shift_id=o.get("shift_id"))
    if kind == LOCK_OFF and (lock.has_times or lock.shift_id):
        raise InputError(f"{ctx}: trava de folga não leva horário nem turno.")
    return lock


def parse_locks(items: Any, employees: list[Employee]) -> list[Lock]:
    ids = {e.id for e in employees}
    locks, seen = [], {}
    for i, o in enumerate(items or ()):
        lk = parse_lock(o, i)
        if lk.employee_id not in ids:
            raise InputError(f"locks[{i}]: pessoa {lk.employee_id!r} não está em employees.")
        key = (lk.employee_id, lk.day)
        if key in seen:
            raise InputError(f"locks[{i}]: já existe trava para {lk.employee_id!r} em {lk.day.isoformat()} "
                             f"(locks[{seen[key]}]).")
        seen[key] = i
        locks.append(lk)
    return locks


def parse_schedule(o: dict, ctx: str = "schedule") -> Schedule:
    s = Schedule(_date(_need(o, "start", ctx), ctx + ".start"), int(_need(o, "days", ctx)))
    for j, c in enumerate(o.get("cells", ())):
        s.cells[(str(_need(c, "employee_id", f"{ctx}.cells[{j}]")), _date(_need(c, "date", f"{ctx}.cells[{j}]"), ctx))] = (
            c.get("shift_id") or None)
    s.workdays = parse_workdays(o.get("workdays"), ctx + ".workdays") or {}
    s.day_workdays = parse_day_workdays(o.get("day_workdays"), ctx + ".day_workdays")
    s.status = str(o.get("status", ""))
    s.status_reason = str(o.get("status_reason", ""))
    return s


_PROFILE_FIELDS = {f.name for f in fields(LegalProfile)}


def parse_profile(o: dict | None, start: date) -> ProfileLike:
    """``{"mode": "timeline"|"fixed", "on": data, ...campos de LegalProfile}``. Padrão: timeline (lei por data)."""
    o = dict(o or {})
    mode = o.pop("mode", "timeline")
    on = o.pop("on", None)
    unknown = set(o) - _PROFILE_FIELDS
    if unknown:
        raise InputError(f"profile: campos desconhecidos {sorted(unknown)}.")
    if mode == "timeline":
        return legal_profile_timeline(**o)
    if mode == "fixed":
        base = legal_profile(_date(on, "profile.on") if on else start)
        return replace(base, **o) if o else base
    raise InputError(f"profile.mode inválido {mode!r} (use \"timeline\" ou \"fixed\").")


# ---------- conversões de saída ----------

def schedule_to_json(s: Schedule) -> dict:
    return {
        "start": s.start.isoformat(), "days": s.days,
        "cells": [{"employee_id": e, "date": d.isoformat(), "shift_id": v} for (e, d), v in sorted(s.cells.items(), key=lambda kv: (kv[0][0], kv[0][1]))],
        "workdays": {k: {"entry": w.entry, "lunch_start": w.lunch_start, "lunch_min": w.lunch_min,
                         "work_min": w.work_min, "exit": w.exit} for k, w in s.workdays.items()},
        "day_workdays": [{"employee_id": e, "date": d.isoformat(), "entry": w.entry, "lunch_start": w.lunch_start,
                          "lunch_min": w.lunch_min, "work_min": w.work_min, "exit": w.exit}
                         for (e, d), w in sorted(s.day_workdays.items())],
        "overtime_min": [{"employee_id": e, "date": d.isoformat(), "minutes": m} for (e, d), m in sorted(s.overtime_min.items())],
        "status": s.status, "status_reason": s.status_reason,
    }


def alert_to_json(a: Alert) -> dict:
    return {"code": a.code, "level": a.level, "employee_id": a.employee_id,
            "day": a.day.isoformat() if a.day else None, "message": a.message, "reference": a.reference}


def night_to_json(nw: NightWeek) -> dict:
    return {"employee_id": nw.employee_id, "week_start": nw.week_start.isoformat(), "clock_min": nw.clock_min,
            "computed_min": nw.computed_min, "premium_min": nw.premium_min}


# ---------- comandos ----------

def _common(req: dict) -> dict:
    employees = [parse_employee(o, i) for i, o in enumerate(req.get("employees", ()))]
    return dict(
        employees=employees,
        shifts={s.id: s for s in (parse_shift(o, i) for i, o in enumerate(req.get("shifts", ())))},
        demands=[parse_demand(o, i) for i, o in enumerate(req.get("demands", ()))],
        daily_minimums=[parse_daily_minimum(o, i) for i, o in enumerate(req.get("daily_minimums", ()))],
        history=parse_schedule(req["history"], "history") if req.get("history") else None,
    )


def cmd_generate(req: dict) -> dict:
    start = _date(_need(req, "start", "pedido"), "start")
    days = int(_need(req, "days", "pedido"))
    if days < 1:
        raise InputError("days precisa ser maior que zero.")
    common = _common(req)
    profile = parse_profile(req.get("profile"), start)
    sched = generate(
        start, days, common["employees"], common["shifts"], common["demands"], profile,
        time_limit_s=float(req.get("time_limit_s", 10)), seed=int(req.get("seed", 0)),
        daily_minimums=common["daily_minimums"], workdays=parse_workdays(req.get("workdays"), "workdays"),
        weekly_hours=req.get("weekly_hours"), workday_options=req.get("workday_options"), history=common["history"],
        locks=parse_locks(req.get("locks"), common["employees"]),
    )
    alerts = validate(sched, common["employees"], common["shifts"], profile, common["demands"],
                      common["daily_minimums"], history=common["history"])
    night = night_report(sched, common["employees"], common["shifts"])
    return {"ok": True, "schedule": schedule_to_json(sched), "alerts": [alert_to_json(a) for a in alerts],
            "night_work": [night_to_json(n) for n in night]}


def cmd_validate(req: dict) -> dict:
    sched = parse_schedule(_need(req, "schedule", "pedido"))
    common = _common(req)
    profile = parse_profile(req.get("profile"), sched.start)
    alerts = validate(sched, common["employees"], common["shifts"], profile, common["demands"],
                      common["daily_minimums"], workdays=parse_workdays(req.get("workdays"), "workdays"),
                      history=common["history"])
    night = night_report(sched, common["employees"], common["shifts"], parse_workdays(req.get("workdays"), "workdays"))
    return {"ok": True, "alerts": [alert_to_json(a) for a in alerts], "night_work": [night_to_json(n) for n in night]}


COMMANDS = {"generate": cmd_generate, "validate": cmd_validate}


def run(command: str, raw: str) -> tuple[dict, int]:
    """Executa um comando sobre o texto JSON ``raw``; devolve (resposta, código de saída)."""
    try:
        if command not in COMMANDS:
            raise InputError(f"comando desconhecido {command!r} (use generate ou validate).")
        try:
            req = json.loads(raw)
        except json.JSONDecodeError as e:
            raise InputError(f"JSON inválido na entrada: {e}.") from None
        if not isinstance(req, dict):
            raise InputError("a entrada precisa ser um objeto JSON.")
        return COMMANDS[command](req), 0
    except InputError as e:
        return {"ok": False, "error": {"type": "entrada_invalida", "message": str(e)}}, 1
    except (ValueError, KeyError, TypeError, NotImplementedError) as e:
        return {"ok": False, "error": {"type": "erro_do_motor", "message": f"{type(e).__name__}: {e}"}}, 1
    except Exception as e:  # noqa: BLE001 - o app precisa sempre receber JSON
        return {"ok": False, "error": {"type": "erro_interno", "message": f"{type(e).__name__}: {e}"}}, 1


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    for stream in (sys.stdin, sys.stdout):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    command = argv[0] if argv else ""
    out, code = run(command, sys.stdin.read() if command in COMMANDS else "")
    sys.stdout.write(json.dumps(out, ensure_ascii=False))
    sys.stdout.write("\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
