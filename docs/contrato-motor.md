# Contrato JSON do motor (`python -m escalas.cli`)

O app (Tauri) chama o motor Python como processo: `generate` e `validate` leem **um objeto JSON no stdin** e escrevem **um objeto JSON no stdout** (UTF-8, uma linha). Datas em `AAAA-MM-DD`. Horários em **minutos desde 00:00** (inteiro) ou texto `"HH:MM"` na entrada; a saída sempre usa minutos.

```
python -m escalas.cli generate < pedido.json
python -m escalas.cli validate < pedido.json
```

No Windows empacotado: `motor.exe generate|validate` (ver `engine/build_sidecar.ps1`).

## Resposta

- Sucesso (código de saída 0): `{"ok": true, ...}`.
- Erro (código 1): `{"ok": false, "error": {"type": "entrada_invalida" | "erro_do_motor" | "erro_interno", "message": "texto em português"}}`.

## Campos comuns (generate e validate)

| Campo | Tipo | Notas |
|---|---|---|
| `employees` | lista | `id` (obrigatório), `name`, `role` ("equipe"), `pattern` ("5x2", "6x2", "12x36", "custom"), `custom_cycle`, `cycle_offset`, `allowed_shifts`, `preferred_shift`, `unavailable` (datas = folga obrigatória), `requested_off`, `entry`, `lunch_start`, `lunch_min` (expediente flexível; o que faltar o motor escolhe) |
| `shifts` | lista | `id`, `name`, `start`, `end`, `break_min`. Vazio = só expediente flexível |
| `demands` | lista | `shift_id`, `role`, `minimum`, `weekday` (0=segunda), `on` |
| `daily_minimums` | lista | `minimum`, `role`, `weekday`, `on` (pessoas mínimas por dia) |
| `profile` | objeto | ver abaixo |
| `history` | Schedule, opcional | escala do período anterior (últimos 14 dias contam) |

### `profile` (perfil legal por data)

- `{"mode": "timeline", ...}` (padrão): a lei muda com a data (`legal_profile_timeline`). **A semana de segunda a domingo segue o perfil da segunda-feira em que começou**: a semana de 14 a 20/12/2026 cruza 16/12/2026 e segue 44 h / 1 folga; de 21/12/2026 em diante, 42 h / 2 folgas; de 16/12/2027, 40 h.
- `{"mode": "fixed", "on": "2026-12-21", ...}`: perfil de uma data, igual em todo o período.
- Em ambos, campos extras sobrescrevem o perfil: `weekly_hours`, `weekly_rest_days`, `daily_hours`, `overtime_max_per_day`, `rest_between_shifts_min`, `max_consecutive_days`, `divisor`, `collective_agreement`.

## Schedule

```json
{
  "start": "2026-12-14", "days": 7,
  "cells": [{"employee_id": "p0", "date": "2026-12-14", "shift_id": "expediente:p0"}],
  "workdays": {"p0": {"entry": 420, "lunch_start": 660, "lunch_min": 90, "work_min": 504, "exit": 1014}},
  "overtime_min": [],
  "status": "ótima", "status_reason": "..."
}
```

- `shift_id` `null` = folga; qualquer valor não vazio = trabalha (com `workdays[employee_id]` quando há expediente flexível).
- `status`: `"ótima"` (provada), `"boa"` (dentro das regras, sem prova de ótimo), `"parcial"` (usada solução de etapa anterior) ou `"sem solução"`; `""` = escala manual. `status_reason` explica em português, inclusive faltas de mínimo diário/cobertura.
- Na entrada (`history`, `schedule`) só `start`, `days` e `cells` são obrigatórios; `workdays` é opcional.

## `generate`

Pedido: campos comuns mais `start`, `days` (obrigatórios), `seed` (0), `time_limit_s` (10), `weekly_hours` (sobrescreve a jornada semanal do perfil), `workdays` (`id -> {entry, lunch_start, lunch_min, work_min}`; se ausente o motor resolve), `workday_options` (ex.: `{"work_days_per_week": 6, "day_min": 720}`).

Resposta: `{"ok": true, "schedule": Schedule, "alerts": [Alert]}`. Os alertas são do validador sobre a escala gerada. Mesma entrada e mesmo `seed` dão a mesma escala.

## `validate`

Pedido: campos comuns mais `schedule` (obrigatório) e `workdays` opcional (somam-se aos de `schedule.workdays`).

Resposta: `{"ok": true, "alerts": [Alert]}`.

## Alert

```json
{"code": "J01", "level": "violacao", "employee_id": "p0", "day": "2026-12-14", "message": "...", "reference": "..."}
```

`level`: `"violacao"`, `"depende_de_acordo"` ou `"aviso"`. `employee_id` e `day` podem ser `null`. Os alertas orientam e nunca bloqueiam.

## Limitações conhecidas

O motor não recebe horário diferente por dia da mesma pessoa; travas de "trabalha com este horário" do app são aplicadas pelo app sobre a escala gerada, e a validação usa o expediente-base da pessoa.
