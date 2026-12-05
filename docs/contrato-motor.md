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
| `shifts` | lista | `id`, `name`, `start`, `end`, `break_min`, `break_start` (opcional, minutos ou `"HH:MM"`: início do intervalo, usado na hora noturna; sem ele o intervalo é suposto fora de 22h–5h enquanto couber). Vazio = só expediente flexível |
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
  "day_workdays": [{"employee_id": "p0", "date": "2026-12-15", "entry": 600, "lunch_start": 840, "lunch_min": 90, "work_min": 504, "exit": 1194}],
  "overtime_min": [],
  "status": "ótima", "status_reason": "..."
}
```

- `shift_id` `null` = folga; qualquer valor não vazio = trabalha (com `workdays[employee_id]` quando há expediente flexível).
- `day_workdays`: expediente diferente **só naquele dia** (vem de uma trava com horário). Nesse dia vale no lugar de `workdays[employee_id]`: horas, descanso de 11 h (saída real de um dia até a entrada real do outro) e os alertas L01/L02/L03/J02 usam esse horário. Sai vazio (`[]`) quando não há.
- `status`: `"ótima"` (provada), `"boa"` (dentro das regras, sem prova de ótimo), `"parcial"` (usada solução de etapa anterior) ou `"sem solução"`; `""` = escala manual. `status_reason` explica em português, inclusive faltas de mínimo diário/cobertura.
- Na entrada (`history`, `schedule`) só `start`, `days` e `cells` são obrigatórios; `workdays` e `day_workdays` são opcionais.

## `generate`

Pedido: campos comuns mais `start`, `days` (obrigatórios), `seed` (0), `time_limit_s` (10), `weekly_hours` (sobrescreve a jornada semanal do perfil), `workdays` (`id -> {entry, lunch_start, lunch_min, work_min}`; se ausente o motor resolve), `workday_options` (ex.: `{"work_days_per_week": 6, "day_min": 720}`), `locks` (travas, abaixo).

Resposta: `{"ok": true, "schedule": Schedule, "alerts": [Alert], "night_work": [NightWork]}`. Os alertas são do validador sobre a escala gerada. Mesma entrada e mesmo `seed` dão a mesma escala, em qualquer máquina (o número de fios da busca é fixo).

`time_limit_s` é o tempo **máximo** (em unidades determinísticas do solver, perto de 1–1,5 s cada). O motor costuma terminar antes: com 20 pessoas 5x2, 28 dias e mínimo diário, ~3,5–4 s numa máquina de 4 núcleos com `time_limit_s` 10 (antes ~15 s; ~30 s no computador do cliente).

### `locks` (travas por pessoa e dia)

```json
"locks": [
  {"employee_id": "p0", "date": "2026-12-15", "type": "work", "entry": "10:00", "lunch_min": 90},
  {"employee_id": "p1", "date": "2026-12-15", "type": "off"},
  {"employee_id": "p2", "date": "2026-12-16", "type": "work", "shift_id": "M"}
]
```

| Campo | Notas |
|---|---|
| `employee_id`, `date`, `type` | obrigatórios. `type`: `"work"` (trabalha nesse dia) ou `"off"` (folga nesse dia) |
| `entry`, `lunch_start`, `lunch_min` | só em `"work"`, opcionais: expediente **só nesse dia** (minutos ou `"HH:MM"`). O que faltar vem do expediente-base da pessoa; sem `lunch_start`, o almoço anda junto com a entrada. Os minutos de trabalho do dia não mudam. Só para quem trabalha com expediente flexível |
| `shift_id` | só em `"work"`, opcional: turno do dia, para quem trabalha em turnos |

- As travas são **regras duras dentro do gerador**: o mínimo por dia, as folgas da semana, as horas e o descanso de 11 h são calculados já com elas (antes o app aplicava as travas depois de gerar e o mínimo não era recalculado). Valem mais que o ciclo fixo (6x2, 12x36).
- Trava impossível (ex.: 7 dias de trabalho seguidos no 5x2, descanso de 11 h entre dois horários travados, trabalho em dia de `unavailable`): só ela fica de fora, a escala sai com `status` `"parcial"` e `status_reason` diz quais travas (pessoa, dia). **Nunca é erro.**
- Erro de entrada (`entrada_invalida`): `type` desconhecido, pessoa que não está em `employees`, duas travas para a mesma pessoa e dia, horário/turno em trava de folga. Trava com horário para quem trabalha em turnos = `erro_do_motor` (use `shift_id`).
- Datas fora do período são ignoradas.

## `validate`

Pedido: campos comuns mais `schedule` (obrigatório, pode trazer `day_workdays`) e `workdays` opcional (somam-se aos de `schedule.workdays`).

Resposta: `{"ok": true, "alerts": [Alert], "night_work": [NightWork]}`.

## Alert

```json
{"code": "J01", "level": "violacao", "employee_id": "p0", "day": "2026-12-14", "message": "...", "reference": "..."}
```

`level`: `"violacao"`, `"depende_de_acordo"` ou `"aviso"` (`N01` = trabalho noturno e adicional, informativo). `employee_id` e `day` podem ser `null`. Os alertas orientam e nunca bloqueiam.

## Hora noturna reduzida e `NightWork`

Entre 22h e 5h a hora vale 52min30s (CLT art. 73, § 1º): cada minuto de relógio nesse horário conta 60/52,5 = 8/7. O gerador (teto de horas da semana) e o validador (J01 semanal e J02 limite diário) usam esse tempo computado; quem não trabalha à noite tem as contas exatamente como antes. O intervalo/almoço não conta como trabalho noturno.

`night_work` lista, por pessoa e semana (segunda a domingo, só dias da escala) com trabalho noturno:

```json
{"employee_id": "p0", "week_start": "2027-01-04", "clock_min": 1680, "computed_min": 1920, "premium_min": 384}
```

`clock_min` = minutos de relógio entre 22h e 5h; `computed_min` = os mesmos com a hora reduzida; `premium_min` = adicional noturno mínimo (20% do tempo computado, CLT art. 73) em minutos de hora normal. Lista vazia sem trabalho noturno. A mesma informação sai como alerta `N01` (`level` `"aviso"`, só informação, nunca violação).

## Limitações conhecidas

Horário diferente por dia só existe via trava (`locks`) ou `day_workdays`; no gerador, os minutos de trabalho do dia travado são sempre os do expediente-base. A curva de almoço (`resolve_workdays`) é calculada com o expediente-base, sem olhar os horários travados.
