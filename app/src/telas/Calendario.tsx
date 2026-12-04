import { useState } from 'react'
import { DIAS, duracao, hora } from '../tempo'
import { folgasSemana, horasSemana } from '../motor'
import type { Celula } from '../motor'
import { useAlertas } from '../hooks'
import type { TelaProps } from './tipos'

const Sol = () => <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></svg>
const Por = () => <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true"><path d="M6 17a6 6 0 0112 0M12 6v3M4.5 10.5L6 12M19.5 10.5L18 12M2 17h20M6 21h12" /></svg>
const Lua = () => <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M20 14.5A8 8 0 019.5 4 8 8 0 1020 14.5z" /></svg>

/** Turno A = entrada antes das 8h30; Turno B = depois; Folga. */
function tipo(c: Celula) {
  if (!c.trabalha) return { nome: 'Folga', bg: '#fff', fg: '#667085', bd: '1.5px dashed #98A2B3', ico: <Lua /> }
  return c.entrada < 510
    ? { nome: 'Turno A', bg: '#E6F4F5', fg: '#0B3B45', bd: '1px solid #B7DDE1', ico: <Sol /> }
    : { nome: 'Turno B', bg: '#EEF0FF', fg: '#25297A', bd: '1px solid #CBD0F5', ico: <Por /> }
}

export function Calendario({ ctx, ir }: TelaProps) {
  const { perfil } = ctx
  const e = perfil.escala
  const D = e.duracaoDia
  const [sel, setSel] = useState<[number, number]>([0, 0])
  const alertas = useAlertas(e, perfil.legal)
  const r = Math.min(sel[0], Math.max(e.pessoas.length - 1, 0))
  const d = sel[1]
  const p = e.pessoas[r]
  const c = p?.celulas[d]
  const t = c && tipo(c)
  const dela = alertas.filter((a) => a.pessoa === r && !(a.id in perfil.aceitos))
  const horas = p ? horasSemana(p, D) : 0
  const folgas = p ? folgasSemana(p) : 0
  const fora = (q: typeof p) => !!q && e.estilo !== '12x36' && (horasSemana(q, D) / 60 > perfil.legal.semanal + 1e-9 || folgasSemana(q) < 2)
  const fim = (x: Celula) => x.entrada + D + x.almocoMin
  const chip = (bg: string, fg: string, bd: string, txt: string) => <span style={{ padding: '4px 12px', borderRadius: 999, background: bg, color: fg, border: bd }}>{txt}</span>

  return (
    <main className="main">
      <header style={{ display: 'flex', flexWrap: 'wrap', gap: 16, alignItems: 'flex-end', justifyContent: 'space-between' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 620 }}>
          <span className="eyebrow">{perfil.nome}</span>
          <h1 style={{ fontSize: 32, fontWeight: 800, color: '#0B3B45' }}>Semana de 14 a 20 de dezembro</h1>
          <p className="lead">Cada pessoa tem entrada, almoço e saída próprios. Clique em um dia para ver os detalhes e os alertas dele. {alertas.some((a) => a.nivel === 'violacao' && !(a.id in perfil.aceitos)) ? 'Onde aparece em vermelho, a escala passa dos limites da lei.' : 'A escala está dentro dos limites da lei.'}</p>
        </div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button className="bt sec" onClick={() => window.print()}>Exportar PDF</button>
          <button className="bt" onClick={() => ir('gerar')}>Gerar escala automática</button>
        </div>
      </header>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, fontSize: 13.5, fontWeight: 600 }}>
        {chip('#E6F4F5', '#0B3B45', '1px solid #B7DDE1', 'Turno A · entra antes das 8h30')}
        {chip('#EEF0FF', '#25297A', '1px solid #CBD0F5', 'Turno B · entra às 8h30 ou depois')}
        {chip('#fff', '#475467', '1.5px dashed #98A2B3', 'Folga')}
      </div>
      <div className="row">
        <section className="cd" style={{ flex: '3 1 640px', minWidth: 0, overflowX: 'auto' }}>
          {e.pessoas.length === 0 ? (
            <p style={{ padding: 28, margin: 0, fontSize: 15.5, color: '#475467' }}>Ainda não há escala neste perfil. Use “Gerar escala automática” para começar.</p>
          ) : (
            <div className="grid">
              <div className="gh" />
              {DIAS.map((x) => <div key={x} className="gh">{x}</div>)}
              {e.pessoas.map((q, i) => {
                const ruim = fora(q)
                return [
                  <div key={'n' + i} className="who">
                    <span className="av" aria-hidden="true">{q.nome.split(' ').map((w) => w[0]).slice(0, 2).join('').toUpperCase()}</span>
                    <span style={{ display: 'flex', flexDirection: 'column', minWidth: 0 }}>
                      <span style={{ fontSize: 15, fontWeight: 600, color: '#101828' }}>{q.nome}</span>
                      <span style={{ fontSize: 13, fontWeight: 600, color: ruim ? '#B42318' : '#667085' }}>{duracao(horasSemana(q, D))}{ruim ? ' · atenção' : ''}</span>
                    </span>
                  </div>,
                  ...q.celulas.map((x, j) => {
                    const k = tipo(x)
                    return (
                      <button key={i + '-' + j} className={'cell' + (i === r && j === d ? ' sel' : '')} onClick={() => setSel([i, j])}
                        aria-label={`${q.nome}, ${DIAS[j]}: ${x.trabalha ? hora(x.entrada) + ' às ' + hora(fim(x)) : 'folga'}`}
                        style={{ border: k.bd, background: k.bg, color: k.fg }}>
                        <span className="top">{k.ico}{k.nome}</span>
                        {x.trabalha && (
                          <span style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                            <span className="tm">{hora(x.entrada)}–{hora(fim(x))}</span>
                            <span className="su">{duracao(D)} de trabalho</span>
                            <span className="su">almoço {hora(x.almocoIni)}–{hora(x.almocoIni + x.almocoMin)}</span>
                          </span>
                        )}
                      </button>
                    )
                  }),
                ]
              })}
            </div>
          )}
        </section>
        {p && c && t && (
          <aside className="cd" style={{ flex: '1 1 300px', padding: 24, display: 'flex', flexDirection: 'column', gap: 14 }}>
            <span className="cap">Detalhes do turno</span>
            <h2 style={{ fontSize: 22, fontWeight: 800, color: '#0B3B45' }}>{p.nome} · {DIAS[d]}</h2>
            <p style={{ margin: 0, fontSize: 15, color: '#475467' }}>
              {c.trabalha
                ? `Entrada ${hora(c.entrada)}, almoço das ${hora(c.almocoIni)} às ${hora(c.almocoIni + c.almocoMin)}, saída ${hora(fim(c))} (${duracao(D)} de trabalho).`
                : 'Dia de folga.'}
            </p>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, padding: 14, borderRadius: 12, background: '#F4F5F7', fontSize: 14.5, color: '#475467' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}><span>Horas normais na semana</span><strong style={{ color: '#101828' }}>{duracao(horas)} de {perfil.legal.semanal} h</strong></div>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}><span>Folgas na semana</span><strong style={{ color: '#101828' }}>{folgas} de 2</strong></div>
            </div>
            {dela.length > 0 ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                <h3 style={{ fontSize: 16, fontWeight: 800, color: '#101828' }}>Alertas desta pessoa</h3>
                {dela.map((a) => {
                  const cor = a.nivel === 'violacao' ? ['#FDA29B', '#FEF3F2', '#FEE4E2', '#912018', 'Violação'] : a.nivel === 'acordo' ? ['#FEDF89', '#FFFAEB', '#FEF0C7', '#93370D', 'Depende de acordo'] : ['#B2DDFF', '#EFF8FF', '#D1E9FF', '#194185', 'Aviso']
                  return (
                    <div key={a.id} style={{ padding: 14, borderRadius: 12, border: `1px solid ${cor[0]}`, background: cor[1], display: 'flex', flexDirection: 'column', gap: 6 }}>
                      <span className="pill" style={{ alignSelf: 'flex-start', background: cor[2], color: cor[3] }}>{cor[4]} · {a.id.split('-')[0]}</span>
                      <strong style={{ fontSize: 15, color: '#101828' }}>{a.titulo}</strong>
                      <span style={{ fontSize: 14, lineHeight: 1.5, color: '#475467' }}>{a.o_que}</span>
                    </div>
                  )
                })}
                <button className="lk" onClick={() => ir('alertas')}>Ver como resolver</button>
              </div>
            ) : (
              <div style={{ padding: 14, borderRadius: 12, background: '#ECFDF3', border: '1px solid #A6F4C5', color: '#05603A', fontSize: 14.5, lineHeight: 1.5 }}>Tudo certo com a semana desta pessoa: dentro das {perfil.legal.semanal} horas e com 2 folgas.</div>
            )}
          </aside>
        )}
      </div>
    </main>
  )
}
