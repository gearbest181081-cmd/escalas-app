// Motor SIMULADO. Hoje roda no navegador com regras simples; depois será
// substituído pelo motor Python (via Tauri). Só api.ts deve importar daqui
// os cálculos de escala/validação; a UI usa os auxiliares puros exportados.
import { DIAS, duracao, hora, lerHora } from './tempo'

export type Estilo = '5x2' | '6x2' | '12x36'

export interface PessoaCfg {
  nome: string
  entrada: string
  almocoIni: string
  almocoMin: string
}

export type Trava =
  | { tipo: 'trabalha'; entrada: string; almocoIni: string; almocoMin: string }
  | { tipo: 'folga' }

export interface ParamsEscala {
  pessoas: PessoaCfg[]
  estilo: Estilo
  semanal: number
  minimo: number
  semente: number
  travas: Record<string, Trava>
}

export interface Celula {
  trabalha: boolean
  entrada: number
  almocoIni: number
  almocoMin: number
  travada: boolean
}

export interface Horario {
  entrada: number
  almocoIni: number
  almocoMin: number
}

export interface PessoaEscala {
  nome: string
  automatico: boolean
  horario: Horario
  celulas: Celula[]
}

export interface Escala {
  estilo: Estilo
  semanal: number
  minimo: number
  /** minutos de trabalho por dia, fora o almoço */
  duracaoDia: number
  pessoas: PessoaEscala[]
  /** resultado do gerador do motor Python: "ótima" | "boa" | "parcial" | "sem solução" (ausente no motor simulado) */
  status?: string
  /** explicação em português do status */
  statusReason?: string
}

export type Nivel = 'violacao' | 'acordo' | 'aviso'

export interface Alerta {
  id: string
  nivel: Nivel
  titulo: string
  o_que: string
  por_que: string
  como_resolver: string
  pessoa?: number
}

export interface PerfilLegal {
  semanal: 42 | 40
  diario: 8 | 9 | 10
  normaColetiva: boolean
}

export const pessoaVazia = (): PessoaCfg => ({ nome: '', entrada: '', almocoIni: '', almocoMin: '' })

export function duracaoDia(estilo: Estilo, semanal: number): number {
  return estilo === '12x36' ? 720 : estilo === '6x2' ? semanal * 10 : semanal * 12
}

const almocoPadrao = (estilo: Estilo) => (estilo === '12x36' ? 60 : 90)
const entradaAuto = (estilo: Estilo, i: number) => (estilo === '12x36' ? (i % 2 ? 1140 : 420) : [456, 480, 540][i % 3])
const almocoAuto = (estilo: Estilo, i: number) =>
  estilo === '12x36' ? entradaAuto(estilo, i) + 360 : 690 + 60 * (i % 3)
const numero = (s: string, d: number) => (s !== '' && !isNaN(+s) ? Math.round(+s) : d)

/** Horário efetivo de uma pessoa: o que foi digitado, senão o escolhido automaticamente. */
export function horarioEfetivo(p: PessoaCfg, i: number, estilo: Estilo): Horario & { automatico: boolean } {
  const e = lerHora(p.entrada)
  const ls = lerHora(p.almocoIni)
  return {
    entrada: e !== null ? e : entradaAuto(estilo, i),
    almocoIni: ls !== null ? ls : almocoAuto(estilo, i),
    almocoMin: numero(p.almocoMin, almocoPadrao(estilo)),
    automatico: p.entrada === '' && p.almocoIni === '' && p.almocoMin === '',
  }
}

/** Mínimo de pessoas na equipe para cobrir `minimo` por dia no estilo escolhido. */
export function pessoasNecessarias(estilo: Estilo, minimo: number): number {
  const diasPorSemana = estilo === '5x2' ? 5 : estilo === '6x2' ? 5.25 : 3.5
  return Math.ceil((minimo * 7) / diasPorSemana - 1e-9)
}

export const chave = (pessoa: number, dia: number) => pessoa + '-' + dia

export function gerar(params: ParamsEscala): Escala {
  const { estilo, semanal, semente, travas } = params
  const pessoas = params.pessoas.filter((p) => p.nome.trim())
  const D = duracaoDia(estilo, semanal)
  const base = pessoas.map((p, i) => horarioEfetivo(p, i, estilo))

  const folgasPorDia = [0, 0, 0, 0, 0, 0, 0]
  const diasFolga = pessoas.map((_, i) => {
    const ordem = [0, 1, 2, 3, 4, 5, 6].sort(
      (a, b) => folgasPorDia[a] - folgasPorDia[b] || ((a + i * 3 + semente) % 7) - ((b + i * 3 + semente) % 7),
    )
    const duas = [ordem[0], ordem[1]]
    duas.forEach((d) => folgasPorDia[d]++)
    return duas
  })
  const padrao = (i: number, d: number) => {
    if (estilo === '5x2') return !diasFolga[i].includes(d)
    if (estilo === '6x2') return 'TTTTTTFF'.charAt((d + i * 2 + semente) % 8) === 'T'
    return 'TF'.charAt((d + i + semente) % 2) === 'T'
  }

  return {
    estilo,
    semanal,
    minimo: params.minimo,
    duracaoDia: D,
    pessoas: pessoas.map((p, i) => ({
      nome: p.nome.trim(),
      automatico: base[i].automatico,
      horario: base[i],
      celulas: [0, 1, 2, 3, 4, 5, 6].map((d) => {
        const t = travas[chave(i, d)]
        if (t && t.tipo === 'folga') return { trabalha: false, ...base[i], travada: true }
        if (t && t.tipo === 'trabalha') {
          const e = lerHora(t.entrada)
          const ls = lerHora(t.almocoIni)
          return {
            trabalha: true,
            entrada: e !== null ? e : base[i].entrada,
            almocoIni: ls !== null ? ls : base[i].almocoIni,
            almocoMin: numero(t.almocoMin, base[i].almocoMin),
            travada: true,
          }
        }
        return { trabalha: padrao(i, d), ...base[i], travada: false }
      }),
    })),
  }
}

export const horasSemana = (p: PessoaEscala, D: number) => p.celulas.filter((c) => c.trabalha).length * D
export const folgasSemana = (p: PessoaEscala) => p.celulas.filter((c) => !c.trabalha).length
export const pessoasPorDia = (e: Escala) =>
  [0, 1, 2, 3, 4, 5, 6].map((d) => e.pessoas.filter((p) => p.celulas[d].trabalha).length)

export function validar(e: Escala, legal: PerfilLegal): Alerta[] {
  const out: Alerta[] = []
  const D = e.duracaoDia
  const n = e.pessoas.length
  const necessarias = pessoasNecessarias(e.estilo, e.minimo)

  if (n < necessarias) {
    const f = necessarias - n
    out.push({
      id: 'C02',
      nivel: 'aviso',
      titulo: 'Equipe menor do que a cobertura pedida',
      o_que: `Para ter ${e.minimo} por dia com ${e.estilo}, a equipe precisa de pelo menos ${necessarias} pessoas. Hoje são ${n}: ${f === 1 ? 'falta 1 pessoa' : 'faltam ' + f + ' pessoas'}.`,
      por_que: 'Este alerta não é sobre a lei, e sim sobre a cobertura mínima que você definiu.',
      como_resolver: 'Cadastre mais gente na equipe ou diminua o mínimo de pessoas por dia.',
    })
  }

  pessoasPorDia(e).forEach((q, d) => {
    if (q < e.minimo)
      out.push({
        id: 'C01-' + d,
        nivel: 'aviso',
        titulo: `${DIAS[d]} sem a cobertura mínima`,
        o_que: `${DIAS[d]} tem ${q} de ${e.minimo} pessoas.`,
        por_que: 'Este alerta não é sobre a lei, e sim sobre a regra de cobertura que você cadastrou.',
        como_resolver: 'Escale mais uma pessoa nesse dia ou diminua o mínimo de pessoas por dia.',
      })
  })

  e.pessoas.forEach((p, i) => {
    const nome = p.nome
    const dias = p.celulas.filter((c) => c.trabalha).length
    const folgas = 7 - dias
    const h = p.horario

    if (h.almocoMin < 60 || h.almocoMin > 120)
      out.push({
        id: `A01-${i}`,
        nivel: 'acordo',
        titulo: `${nome} tem almoço de ${h.almocoMin} min`,
        o_que: `O almoço de ${nome} dura ${h.almocoMin} minutos.`,
        por_que: 'A CLT pede intervalo de 1h a 2h para jornadas longas. Fora disso, só com acordo ou norma coletiva.',
        como_resolver: 'Ajuste o almoço para entre 60 e 120 minutos, ou cadastre a norma coletiva no perfil legal.',
        pessoa: i,
      })

    if (h.almocoIni <= h.entrada || h.almocoIni - h.entrada >= D)
      out.push({
        id: `A02-${i}`,
        nivel: 'aviso',
        titulo: `Almoço de ${nome} fora do expediente`,
        o_que: `A entrada é às ${hora(h.entrada)} e o almoço começa às ${hora(h.almocoIni)}, fora do período de trabalho.`,
        por_que: 'O almoço deve acontecer no meio do expediente. Este alerta é só um aviso, não é ilegal.',
        como_resolver: 'Mude o horário de entrada ou o início do almoço.',
        pessoa: i,
      })

    if (e.estilo === '12x36') return

    if ((dias * D) / 60 > legal.semanal + 1e-9)
      out.push({
        id: `J01-${i}`,
        nivel: 'violacao',
        titulo: `${nome} passou de ${legal.semanal} horas na semana`,
        o_que: `${nome} tem ${duracao(dias * D)} de trabalho de 14 a 20 de dezembro, e o limite é ${legal.semanal} horas.`,
        por_que: 'A Emenda Constitucional 141 reduziu a jornada máxima semanal de 44 para 42 horas, sem reduzir o salário.',
        como_resolver: 'Troque um dos dias por folga e peça para outra pessoa cobrir esse turno.',
        pessoa: i,
      })

    if (folgas < 2)
      out.push({
        id: `D01-${i}`,
        nivel: 'violacao',
        titulo: `${nome} só tem ${folgas} folga${folgas === 1 ? '' : 's'} na semana`,
        o_que: `${nome} trabalha ${dias} dias e folga ${folgas}.`,
        por_que: legal.normaColetiva
          ? 'A lei pede 2 folgas por semana. Com norma coletiva vale a média de 2 por mês, mas nunca mais de 6 dias seguidos de trabalho.'
          : 'A lei garante 2 folgas por semana. Com norma coletiva vale a média de 2 por mês, mas nunca mais de 6 dias seguidos de trabalho.',
        como_resolver: 'Dê folga em um dos dias de trabalho e cubra o turno com outra pessoa.',
        pessoa: i,
      })

    for (let d = 0; d < 6; d++) {
      const a = p.celulas[d]
      const b = p.celulas[d + 1]
      if (!a.trabalha || !b.trabalha) continue
      const descanso = 1440 - (a.entrada + D + a.almocoMin) + b.entrada
      if (descanso < 660) {
        out.push({
          id: `R01-${i}`,
          nivel: 'violacao',
          titulo: `${nome} descansa menos de 11 horas entre turnos`,
          o_que: `${nome} descansa só ${duracao(descanso)} entre ${DIAS[d]} e ${DIAS[d + 1]}.`,
          por_que: 'A lei exige pelo menos 11 horas de descanso entre o fim de um turno e o começo do próximo.',
          como_resolver: 'Atrase a entrada do dia seguinte ou dê folga em um dos dois dias.',
          pessoa: i,
        })
        break
      }
    }
  })
  return out
}
