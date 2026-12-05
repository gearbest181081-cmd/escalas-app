// Camada de acesso ao motor de escalas. Dentro do Tauri (window.__TAURI__) chama o motor Python
// (comandos `gerar_escala` e `validar`, contrato em docs/contrato-motor.md). No navegador (npm run dev)
// mantém o motor SIMULADO de motor.ts.
import { chave, duracaoDia, gerar, horarioEfetivo, validar as validarSimulado } from './motor'
import type { Alerta, Celula, Escala, Nivel, ParamsEscala, PerfilLegal, PessoaCfg, PessoaEscala } from './motor'
import { lerHora } from './tempo'

export type { Alerta, Escala, ParamsEscala, PerfilLegal }

interface TauriGlobal {
  core?: { invoke?: (cmd: string, args?: Record<string, unknown>) => Promise<unknown> }
}
const tauri = (): TauriGlobal | undefined => (window as unknown as { __TAURI__?: TauriGlobal }).__TAURI__
const invoke = (cmd: string, args: Record<string, unknown>): Promise<unknown> => {
  const f = tauri()?.core?.invoke
  if (!f) return Promise.reject(new Error('Tauri indisponível'))
  return f(cmd, args)
}

// ---- JSON do motor (docs/contrato-motor.md) ----
interface MotorWorkday { entry: number; lunch_start: number; lunch_min: number; work_min: number }
interface MotorDayWorkday extends MotorWorkday { employee_id: string; date: string }
interface MotorLock { employee_id: string; date: string; type: 'work' | 'off'; entry?: number; lunch_start?: number; lunch_min?: number }
interface MotorSchedule {
  start: string
  days: number
  cells: { employee_id: string; date: string; shift_id: string | null }[]
  workdays: Record<string, MotorWorkday>
  /** expediente diferente só num dia (trava com horário) */
  day_workdays?: MotorDayWorkday[]
  status: string
  status_reason: string
}
interface MotorAlert { code: string; level: string; employee_id: string | null; day: string | null; message: string; reference: string }
type MotorResposta = { ok: true; schedule?: MotorSchedule; alerts: MotorAlert[] } | { ok: false; error: { type: string; message: string } }

const INICIO = new Date(Date.UTC(2026, 11, 14)) // a escala do app é a semana de 14 a 20/12/2026
const DIAS_ISO = [0, 1, 2, 3, 4, 5, 6].map((d) => new Date(INICIO.getTime() + d * 86400000).toISOString().slice(0, 10))
const idPessoa = (i: number) => 'p' + i

const num = (s: string): number | undefined => (s !== '' && !isNaN(+s) ? Math.round(+s) : undefined)

function perfilMotor(semanal: number, normaColetiva: boolean) {
  // lei por data (a semana de 14 a 20/12 cruza 16/12/2026); a jornada semanal é a escolhida pela empresa
  return { mode: 'timeline', weekly_hours: semanal, collective_agreement: normaColetiva }
}

async function chamar(cmd: 'gerar_escala' | 'validar', pedido: unknown): Promise<Extract<MotorResposta, { ok: true }>> {
  const r = (await invoke(cmd, { pedido })) as MotorResposta
  if (!r.ok) throw new Error(r.error.message)
  return r
}

async function gerarPeloMotor(params: ParamsEscala): Promise<Escala> {
  const { estilo, semanal, minimo, semente, travas } = params
  const pessoas = params.pessoas.filter((p) => p.nome.trim())
  const D = duracaoDia(estilo, semanal)
  const employees = pessoas.map((p, i) => {
    const e = lerHora(p.entrada)
    const ls = lerHora(p.almocoIni)
    const lm = num(p.almocoMin)
    return {
      id: idPessoa(i), name: p.nome.trim(), role: 'equipe', pattern: estilo,
      ...(e !== null ? { entry: e } : {}), ...(ls !== null ? { lunch_start: ls } : {}), ...(lm !== undefined ? { lunch_min: lm } : {}),
    }
  })
  // travas vão para o motor, que as trata como regra dura: o mínimo por dia e as folgas são recalculados
  // com elas, e o descanso de 11 h usa o horário travado de cada dia
  const locks: MotorLock[] = []
  pessoas.forEach((_, i) => DIAS_ISO.forEach((date, d) => {
    const t = travas[chave(i, d)]
    if (!t) return
    if (t.tipo === 'folga') { locks.push({ employee_id: idPessoa(i), date, type: 'off' }); return }
    const e = lerHora(t.entrada)
    const ls = lerHora(t.almocoIni)
    const lm = num(t.almocoMin)
    locks.push({
      employee_id: idPessoa(i), date, type: 'work',
      ...(e !== null ? { entry: e } : {}), ...(ls !== null ? { lunch_start: ls } : {}), ...(lm !== undefined ? { lunch_min: lm } : {}),
    })
  }))
  const workday_options = estilo === '12x36' ? { day_min: 720 } : { work_days_per_week: estilo === '6x2' ? 6 : 5 }
  const r = await chamar('gerar_escala', {
    start: DIAS_ISO[0], days: 7, seed: semente, time_limit_s: 5, employees, locks,
    daily_minimums: [{ minimum: minimo }], workday_options,
    profile: perfilMotor(semanal, false),
  })
  const s = r.schedule!
  const trabalha = new Set(s.cells.filter((c) => c.shift_id).map((c) => c.employee_id + '|' + c.date))
  const doDia = new Map((s.day_workdays ?? []).map((w) => [w.employee_id + '|' + w.date, w]))
  const pessoasEscala: PessoaEscala[] = pessoas.map((p: PessoaCfg, i) => {
    const wd = s.workdays[idPessoa(i)]
    const ef = horarioEfetivo(p, i, estilo)
    const horario = wd ? { entrada: wd.entry, almocoIni: wd.lunch_start, almocoMin: wd.lunch_min } : { entrada: ef.entrada, almocoIni: ef.almocoIni, almocoMin: ef.almocoMin }
    const celulas: Celula[] = DIAS_ISO.map((dia, d) => {
      // a escala já vem do motor com as travas (uma trava impossível fica de fora e o status diz qual)
      const k = idPessoa(i) + '|' + dia
      const w = doDia.get(k)
      const h = w ? { entrada: w.entry, almocoIni: w.lunch_start, almocoMin: w.lunch_min } : horario
      return { trabalha: trabalha.has(k), ...h, travada: !!travas[chave(i, d)] }
    })
    return { nome: p.nome.trim(), automatico: p.entrada === '' && p.almocoIni === '' && p.almocoMin === '', horario, celulas }
  })
  return { estilo, semanal, minimo, duracaoDia: D, pessoas: pessoasEscala, status: s.status, statusReason: s.status_reason }
}

const TITULOS: Record<string, string> = {
  J01: 'Passou do limite de horas da semana', J02: 'Jornada do dia acima do limite',
  D01: 'Folgas a menos na semana', D02: 'Folgas a menos no mês', D03: 'Dias seguidos demais', D04: 'Descanso curto entre turnos',
  L01: 'Almoço fora do previsto', L02: 'Almoço não cabe no expediente', L03: 'Intervalo curto para a jornada',
  C01: 'Turno sem a cobertura pedida', C02: 'Pessoa escalada em dia de férias ou afastamento', C04: 'Dia sem a cobertura mínima',
  C05: 'Equipe menor do que o mínimo pedido', T01: 'Turno que não existe mais',
}
const COMO: Record<string, string> = {
  J01: 'Troque um dos dias por folga e peça para outra pessoa cobrir esse turno.',
  J02: 'Reduza as horas do dia ou ajuste o horário de entrada e saída.',
  D01: 'Dê folga em um dos dias de trabalho e cubra o turno com outra pessoa.',
  D02: 'Dê mais folgas no mês ou revise a norma coletiva no perfil legal.',
  D03: 'Coloque uma folga antes do sétimo dia de trabalho seguido.',
  D04: 'Atrase a entrada do dia seguinte ou dê folga em um dos dois dias.',
  L01: 'Ajuste o almoço para entre 60 e 120 minutos, ou cadastre a norma coletiva no perfil legal.',
  L02: 'Mude o horário de entrada ou o início do almoço.',
  L03: 'Aumente o intervalo ou reduza a jornada do dia.',
  C01: 'Escale mais uma pessoa nesse turno ou diminua o mínimo.',
  C04: 'Escale mais uma pessoa nesse dia ou diminua o mínimo de pessoas por dia.',
  C05: 'Cadastre mais gente na equipe ou diminua o mínimo de pessoas por dia.',
}
const NIVEL: Record<string, Nivel> = { violacao: 'violacao', depende_de_acordo: 'acordo', aviso: 'aviso' }

function alertaDoMotor(a: MotorAlert, n: number): Alerta {
  const pessoa = a.employee_id?.startsWith('p') ? Number(a.employee_id.slice(1)) : undefined
  return {
    id: [a.code, pessoa ?? '', a.day ?? ''].join('-') + (n ? '#' + n : ''),
    nivel: NIVEL[a.level] ?? 'aviso',
    titulo: TITULOS[a.code] ?? a.code,
    o_que: a.message,
    por_que: a.reference ? `Referência: ${a.reference}.` : 'Este alerta é uma orientação, não bloqueia a escala.',
    como_resolver: COMO[a.code] ?? 'Revise a escala nesse ponto.',
    ...(pessoa !== undefined && !isNaN(pessoa) ? { pessoa } : {}),
  }
}

async function validarPeloMotor(e: Escala, legal: PerfilLegal): Promise<Alerta[]> {
  const cells = e.pessoas.flatMap((p, i) => p.celulas.map((c, d) => ({ employee_id: idPessoa(i), date: DIAS_ISO[d], shift_id: c.trabalha ? 'expediente' : null })))
  const workdays = Object.fromEntries(e.pessoas.map((p, i) => [idPessoa(i), {
    entry: p.horario.entrada, lunch_start: p.horario.almocoIni, lunch_min: p.horario.almocoMin, work_min: e.duracaoDia,
  }]))
  // horário diferente num dia (trava ou ajuste na tela): o validador confere aquele dia com o horário real
  const day_workdays = e.pessoas.flatMap((p, i) => p.celulas.flatMap((c, d) =>
    c.trabalha && (c.entrada !== p.horario.entrada || c.almocoIni !== p.horario.almocoIni || c.almocoMin !== p.horario.almocoMin)
      ? [{ employee_id: idPessoa(i), date: DIAS_ISO[d], entry: c.entrada, lunch_start: c.almocoIni, lunch_min: c.almocoMin, work_min: e.duracaoDia }]
      : []))
  const r = await chamar('validar', {
    schedule: { start: DIAS_ISO[0], days: 7, cells, workdays, day_workdays },
    employees: e.pessoas.map((p, i) => ({ id: idPessoa(i), name: p.nome, role: 'equipe', pattern: e.estilo })),
    daily_minimums: [{ minimum: e.minimo }],
    profile: perfilMotor(legal.semanal, legal.normaColetiva),
  })
  const vistos = new Map<string, number>()
  return r.alerts.map((a) => {
    const base = [a.code, a.employee_id ?? '', a.day ?? ''].join('-')
    const n = vistos.get(base) ?? 0
    vistos.set(base, n + 1)
    return alertaDoMotor(a, n)
  })
}

export async function gerarEscala(params: ParamsEscala): Promise<Escala> {
  return tauri() ? gerarPeloMotor(params) : gerar(params)
}

export async function validar(escala: Escala, legal: PerfilLegal): Promise<Alerta[]> {
  return tauri() ? validarPeloMotor(escala, legal) : validarSimulado(escala, legal)
}
