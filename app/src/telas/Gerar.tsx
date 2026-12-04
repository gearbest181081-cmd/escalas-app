import { useEffect, useState } from 'react'
import { gerarEscala } from '../api'
import type { Escala } from '../api'
import { chave, duracaoDia, horarioEfetivo, horasSemana, folgasSemana, pessoasNecessarias, pessoaVazia, pessoasPorDia } from '../motor'
import type { Estilo, PessoaCfg, Trava } from '../motor'
import { useAlertas } from '../hooks'
import { DIAS, duracao, hora, horaCampo } from '../tempo'
import type { TelaProps } from './tipos'

const ESTILOS: Estilo[] = ['5x2', '6x2', '12x36']
const TEXTO_ESTILO: Record<Estilo, string> = {
  '5x2': '5 dias de trabalho e 2 de folga por semana. O programa escolhe as folgas.',
  '6x2': '6 dias de trabalho seguidos e 2 de folga.',
  '12x36': 'Turnos de 12 horas em dias alternados. A lei é conferida pela média do mês.',
}
const T = ({ children }: { children: string }) => <span className="sec-t">{children}</span>

export function Gerar({ ctx }: TelaProps) {
  const { perfil, atualizar } = ctx
  const cfg = perfil.config
  const { pessoas, estilo, semanal, minimo } = cfg
  const [passo, setPasso] = useState<1 | 2>(1)
  const [semente, setSemente] = useState(0)
  const [travas, setTravas] = useState<Record<string, Trava>>({})
  const [sel, setSel] = useState<[number, number]>([0, 0])
  const [aprovada, setAprovada] = useState(false)
  const [rascunho, setRascunho] = useState<Escala | null>(null)
  const alertas = useAlertas(rascunho, perfil.legal)

  const setCfg = (patch: Partial<typeof cfg>, limparTravas = false) => {
    atualizar({ config: { ...cfg, ...patch } })
    if (limparTravas) setTravas({})
  }
  const setPessoa = (i: number, patch: Partial<PessoaCfg>) => setCfg({ pessoas: pessoas.map((p, j) => (j === i ? { ...p, ...patch } : p)) })

  useEffect(() => {
    if (passo !== 2) return
    let vivo = true
    gerarEscala({ pessoas, estilo, semanal, minimo, semente, travas }).then((e) => vivo && setRascunho(e))
    return () => { vivo = false }
  }, [passo, pessoas, estilo, semanal, minimo, semente, travas])

  const D = duracaoDia(estilo, semanal)
  const nomeadas = pessoas.filter((p) => p.nome.trim())
  const n = pessoas.length
  const necessarias = pessoasNecessarias(estilo, minimo)
  const falta = n < necessarias
  const efs = pessoas.map((p, i) => horarioEfetivo(p, i, estilo))
  const campos = (i: number): [string, 'entrada' | 'almocoIni' | 'almocoMin', string][] => [
    ['Entrada', 'entrada', horaCampo(efs[i].entrada)],
    ['Almoço às', 'almocoIni', horaCampo(efs[i].almocoIni)],
    ['Almoço (min)', 'almocoMin', String(efs[i].almocoMin)],
  ]

  const passoChip = (num: number, txt: string) => {
    const on = passo === num
    return (
      <span style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '6px 14px 6px 8px', borderRadius: 999, background: on ? '#0B3B45' : '#fff', color: on ? '#fff' : '#667085' }}>
        <span style={{ width: 24, height: 24, borderRadius: '50%', background: on ? '#0B6E78' : '#667085', color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 13 }}>{num}</span>{txt}
      </span>
    )
  }

  // ---- passo 2: ajustes por dia ----
  const e = rascunho
  const r = Math.min(sel[0], Math.max((e?.pessoas.length ?? 1) - 1, 0))
  const dSel = sel[1]
  const k = chave(r, dSel)
  const trava = travas[k]
  const celSel = e?.pessoas[r]?.celulas[dSel]
  const quem = e?.pessoas[r]?.nome.split(' ')[0] || 'a pessoa'
  const setTrava = (t: Trava) => { setTravas({ ...travas, [k]: t }); setAprovada(false) }
  const campoDia = (label: string, f: 'entrada' | 'almocoIni' | 'almocoMin', ph: string) => (
    <label className="fld" key={f}>{label}
      <input className="inp" style={{ width: 92 }} value={trava?.tipo === 'trabalha' ? trava[f] : ''} placeholder={ph}
        onChange={(ev) => setTrava({ ...{ entrada: '', almocoIni: '', almocoMin: '' }, ...(trava?.tipo === 'trabalha' ? trava : {}), tipo: 'trabalha', [f]: ev.target.value } as Trava)} />
    </label>
  )
  const campoSemana = (label: string, f: 'entrada' | 'almocoIni' | 'almocoMin', ph: string) => {
    const idx = pessoas.findIndex((p) => p.nome.trim() === e?.pessoas[r]?.nome)
    return (
      <label className="fld" key={f}>{label}
        <input className="inp" style={{ width: 92 }} value={idx >= 0 ? pessoas[idx][f] : ''} placeholder={ph}
          onChange={(ev) => idx >= 0 && setPessoa(idx, { [f]: ev.target.value })} />
      </label>
    )
  }
  const hs = e ? e.pessoas[r] : undefined
  const trabalhando = e ? pessoasPorDia(e) : []

  return (
    <main className="main">
      <header style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 680 }}>
        <span className="eyebrow">{perfil.nome}</span>
        <h1 style={{ fontSize: 32, fontWeight: 800, color: '#0B3B45' }}>Gerar escala automática</h1>
        <p className="lead">Digite só os nomes da equipe. O programa sugere uma escala para a semana de 14 a 20 de dezembro, e você revisa e ajusta o que precisar.</p>
      </header>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', fontSize: 14, fontWeight: 600 }}>
        {passoChip(1, 'Equipe')}
        {passoChip(2, 'Revisar e ajustar')}
      </div>

      {passo === 1 && (
        <div className="row" style={{ maxWidth: 1000 }}>
          <section className="cd" style={{ flex: '3 1 440px', padding: 28, display: 'flex', flexDirection: 'column', gap: 22 }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <T>Jornada da empresa</T>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {[42, 40].map((w) => <button key={w} className="opt" aria-pressed={semanal === w} onClick={() => setCfg({ semanal: w }, true)}>{w} horas por semana</button>)}
              </div>
              <span className="hint">{estilo === '12x36' ? 'Turnos de 12 h; a jornada semanal é conferida pela média do mês.' : `${semanal} h em ${estilo === '6x2' ? 6 : 5} dias = ${duracao(D)} de trabalho por dia, fora o almoço. A saída é calculada: entrada + ${duracao(D)} + almoço.`}</span>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <T>Equipe</T>
              <span className="hint">Digite o nome de cada pessoa. Se quiser, defina a entrada e o almoço (qualquer horário, por exemplo sair às 10h e voltar às 12h). O que ficar em branco, o programa escolhe sozinho, escalonando os almoços.</span>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                {pessoas.map((p, i) => (
                  <div key={i} style={{ display: 'flex', flexDirection: 'column', gap: 10, padding: 12, borderRadius: 14, background: '#F9FAFB', border: '1px solid #EAECF0' }}>
                    <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
                      <input className="inp" value={p.nome} onChange={(ev) => setPessoa(i, { nome: ev.target.value })} placeholder="Nome da pessoa" aria-label="Nome da pessoa"
                        style={{ flex: '1 1 180px', minWidth: 0, minHeight: 44, padding: '0 14px', fontSize: 16 }} />
                      <button onClick={() => setCfg({ pessoas: pessoas.filter((_, j) => j !== i) }, true)} aria-label="Remover pessoa"
                        style={{ width: 44, height: 44, borderRadius: 10, background: 'transparent', border: 0, color: '#667085', cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
                      </button>
                    </div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'flex-end' }}>
                      {campos(i).map(([label, f, ph]) => (
                        <label key={f} className="fld">{label}
                          <input className="inp" style={{ width: 104 }} value={p[f]} placeholder={ph} onChange={(ev) => setPessoa(i, { [f]: ev.target.value })} />
                        </label>
                      ))}
                      <span className="fld">Saída (calculada)
                        <span style={{ minHeight: 40, display: 'flex', alignItems: 'center', padding: '0 12px', borderRadius: 10, background: '#E6F4F5', color: '#0B3B45', fontSize: 15, fontWeight: 700 }}>{hora(efs[i].entrada + D + efs[i].almocoMin)}</span>
                      </span>
                      {efs[i].automatico && <span style={{ fontSize: 13, fontWeight: 600, color: '#0B6E78', paddingBottom: 10 }}>Automático</span>}
                    </div>
                  </div>
                ))}
              </div>
              <div>
                <button onClick={() => setCfg({ pessoas: [...pessoas, pessoaVazia()] })}
                  style={{ display: 'inline-flex', alignItems: 'center', gap: 8, minHeight: 44, padding: '0 16px', borderRadius: 12, fontSize: 15, fontWeight: 600, color: '#0B6E78', background: 'transparent', border: '1.5px dashed #98A2B3', cursor: 'pointer' }}>
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>Adicionar pessoa
                </button>
                <span style={{ fontSize: 14, fontWeight: 500, color: '#667085', marginLeft: 8 }}>{nomeadas.length} {nomeadas.length === 1 ? 'pessoa' : 'pessoas'}</span>
              </div>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <T>Mínimo de pessoas por dia</T>
              <span className="hint">Para comércios que abrem todos os dias. O programa reveza as folgas para sempre ter pelo menos essa quantidade de gente.</span>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                <button className="opt" style={{ width: 44, padding: 0, fontSize: 22, fontWeight: 700 }} aria-label="Diminuir o mínimo" onClick={() => setCfg({ minimo: Math.max(1, minimo - 1) }, true)}>−</button>
                <span aria-live="polite" style={{ minWidth: 56, textAlign: 'center', fontFamily: 'Manrope,sans-serif', fontSize: 28, fontWeight: 800, color: '#0B3B45' }}>{minimo}</span>
                <button className="opt" style={{ width: 44, padding: 0, fontSize: 22, fontWeight: 700 }} aria-label="Aumentar o mínimo" onClick={() => setCfg({ minimo: Math.min(10, minimo + 1) }, true)}>+</button>
                {[3, 4, 5].map((v) => <button key={v} className="opt sm" aria-pressed={minimo === v} onClick={() => setCfg({ minimo: v }, true)}>{v} por dia</button>)}
              </div>
              <span style={{ fontSize: 14.5, lineHeight: 1.5, fontWeight: 600, color: falta ? '#B42318' : '#05603A' }}>
                Com {estilo}, para ter {minimo} por dia você precisa de pelo menos {necessarias} pessoas.{falta ? ` Hoje são ${n}: faltam ${necessarias - n}.` : ` Sua equipe de ${n} é suficiente.`}
              </span>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <T>Estilo da escala</T>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {ESTILOS.map((s) => <button key={s} className="opt" aria-pressed={estilo === s} onClick={() => { setCfg({ estilo: s }, true); setSemente(0) }}>{s}</button>)}
              </div>
              <span className="hint">{TEXTO_ESTILO[estilo]}</span>
            </div>
            <div>
              <button className="bt" style={{ minHeight: 52, padding: '0 28px', borderRadius: 14, fontWeight: 700, fontSize: 17 }}
                onClick={() => { if (nomeadas.length) { setCfg({ pessoas: nomeadas }); setPasso(2); setSel([0, 0]); setAprovada(false); setTravas({}); setSemente(0) } }}>Sugerir escala</button>
            </div>
          </section>
          <aside className="cd" style={{ flex: '2 1 280px', padding: 22, display: 'flex', flexDirection: 'column', gap: 10 }}>
            <strong style={{ fontSize: 16, color: '#0B3B45' }}>O que o programa faz por você</strong>
            <span style={{ fontSize: 14.5, lineHeight: 1.6, color: '#475467' }}>Respeita o limite de {perfil.legal.semanal} horas e as 2 folgas por semana, confere o descanso de 11 horas entre turnos e distribui a equipe entre manhã e tarde.<br /><br />Depois você pode trocar qualquer horário, travar o que não deve mudar e avisar quando alguém não pode trabalhar em certo turno.</span>
          </aside>
        </div>
      )}

      {passo === 2 && e && (
        <>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, justifyContent: 'space-between', alignItems: 'center' }}>
            <button className="bt sec" onClick={() => setPasso(1)}>Voltar aos nomes</button>
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
              <button className="bt sec" onClick={() => { setSemente(semente + 1); setAprovada(false) }}>Gerar de novo, mantendo o que travei</button>
              <button className="bt" style={{ fontWeight: 700 }} onClick={() => { atualizar({ escala: e, aceitos: {} }); setAprovada(true) }}>{aprovada ? 'Escala aprovada' : 'Aprovar escala'}</button>
            </div>
          </div>
          {e.status && (
            <div role="status" style={{ padding: '12px 18px', borderRadius: 14, background: '#F2F4F7', border: '1px solid #EAECF0', display: 'flex', flexDirection: 'column', gap: 4 }}>
              <strong style={{ fontSize: 15, color: '#0B3B45' }}>Resultado do gerador: {e.status}</strong>
              {e.statusReason && <span style={{ fontSize: 14.5, color: '#475467' }}>{e.statusReason}</span>}
            </div>
          )}
          {alertas.length > 0 ? (
            <div style={{ padding: '16px 20px', borderRadius: 14, background: '#FFFAEB', border: '1px solid #FEDF89', display: 'flex', flexDirection: 'column', gap: 6 }}>
              <strong style={{ fontSize: 15, color: '#93370D' }}>Atenção: {alertas.length} {alertas.length === 1 ? 'alerta' : 'alertas'}. Você pode manter assim, mas o programa vai registrar o alerta.</strong>
              {alertas.map((a) => <span key={a.id} style={{ fontSize: 14.5, color: '#475467' }}>{a.o_que}</span>)}
            </div>
          ) : (
            <div style={{ padding: '16px 20px', borderRadius: 14, background: '#ECFDF3', border: '1px solid #A6F4C5', fontSize: 15, fontWeight: 600, color: '#05603A' }}>
              {aprovada ? 'Escala aprovada. Ela foi salva e já aparece no Calendário.' : `Tudo certo com a lei e todos os dias têm pelo menos ${minimo} pessoas.`}
            </div>
          )}
          {aprovada && alertas.length > 0 && <div role="status" style={{ fontSize: 14.5, fontWeight: 600, color: '#05603A' }}>Escala aprovada e salva. Ela já aparece no Calendário.</div>}
          <div className="row">
            <section className="cd" style={{ flex: '3 1 640px', minWidth: 0, overflowX: 'auto' }}>
              <div className="grid">
                <div className="gh" />
                {DIAS.map((x) => <div key={x} className="gh">{x}</div>)}
                {e.pessoas.map((q, i) => {
                  const ruim = e.estilo !== '12x36' && (horasSemana(q, D) / 60 > perfil.legal.semanal + 1e-9 || folgasSemana(q) < 2)
                  return [
                    <div key={'n' + i} className="who">
                      <span className="av" aria-hidden="true">{q.nome.split(' ').map((w) => w[0]).slice(0, 2).join('').toUpperCase()}</span>
                      <span style={{ display: 'flex', flexDirection: 'column', minWidth: 0 }}>
                        <span style={{ fontSize: 15, fontWeight: 600, color: '#101828' }}>{q.nome}</span>
                        <span style={{ fontSize: 13, fontWeight: 600, color: ruim ? '#B42318' : '#667085' }}>{duracao(horasSemana(q, D))}{q.automatico ? ' · automático' : ''}</span>
                      </span>
                    </div>,
                    ...q.celulas.map((x, j) => {
                      const cedo = x.entrada < 510
                      const fim = x.entrada + D + x.almocoMin
                      return (
                        <button key={i + '-' + j} className={'cell' + (i === r && j === dSel ? ' sel' : '')} onClick={() => setSel([i, j])}
                          aria-label={`${q.nome}, ${DIAS[j]}: ${x.trabalha ? hora(x.entrada) + ' às ' + hora(fim) : 'folga'}`}
                          style={x.trabalha
                            ? { border: cedo ? '1px solid #B7DDE1' : '1px solid #CBD0F5', background: cedo ? '#E6F4F5' : '#EEF0FF', color: cedo ? '#0B3B45' : '#25297A' }
                            : { border: '1.5px dashed #98A2B3', background: '#fff', color: '#667085' }}>
                          <span className="top">
                            {!x.trabalha && <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M20 14.5A8 8 0 019.5 4 8 8 0 1020 14.5z" /></svg>}
                            {x.trabalha ? duracao(D) : 'Folga'}
                            {x.travada && <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#0B6E78" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" role="img" aria-label="Horário travado"><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V8a4 4 0 018 0v3" /></svg>}
                          </span>
                          {x.trabalha && (
                            <span style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                              <span className="tm">{hora(x.entrada)}–{hora(fim)}</span>
                              <span className="su">almoço {hora(x.almocoIni)}–{hora(x.almocoIni + x.almocoMin)}</span>
                            </span>
                          )}
                        </button>
                      )
                    }),
                  ]
                })}
                <div style={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', padding: '4px 8px' }}>
                  <span style={{ fontSize: 14.5, fontWeight: 700, color: '#0B3B45' }}>Pessoas no dia</span>
                  <span style={{ fontSize: 12.5, color: '#667085' }}>mínimo {minimo}</span>
                </div>
                {trabalhando.map((w, j) => (
                  <div key={j} style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: 44, borderRadius: 12, fontSize: 17, fontWeight: 700, background: w < minimo ? '#FEE4E2' : '#D1FADF', color: w < minimo ? '#912018' : '#05603A' }}>{w}</div>
                ))}
              </div>
            </section>
            {hs && celSel && (
              <aside className="cd" style={{ flex: '1 1 320px', padding: 24, display: 'flex', flexDirection: 'column', gap: 16 }}>
                <span className="cap">Ajustar este dia</span>
                <h2 style={{ fontSize: 21, fontWeight: 800, color: '#0B3B45' }}>{hs.nome} · {DIAS[dSel]}</h2>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <button className="opt" aria-pressed={celSel.trabalha} onClick={() => setTrava({ tipo: 'trabalha', entrada: '', almocoIni: '', almocoMin: '' })}>Trabalha</button>
                  <button className="opt" aria-pressed={!celSel.trabalha} onClick={() => setTrava({ tipo: 'folga' })}>Folga</button>
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <strong style={{ fontSize: 15, color: '#101828' }}>Horário só neste dia</strong>
                  <span style={{ fontSize: 13.5, lineHeight: 1.5, color: '#667085' }}>Por força maior, mude a entrada ou o almoço de {quem} apenas neste dia. O horário fica travado.</span>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                    {campoDia('Entrada', 'entrada', horaCampo(celSel.entrada))}
                    {campoDia('Almoço às', 'almocoIni', horaCampo(celSel.almocoIni))}
                    {campoDia('Almoço (min)', 'almocoMin', String(celSel.almocoMin))}
                  </div>
                  {trava && (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6, padding: 12, borderRadius: 12, background: '#E6F4F5', color: '#0B3B45', fontSize: 14, lineHeight: 1.5 }}>
                      <span><strong>Dia travado.</strong> Ao gerar de novo, o programa não muda este dia.</span>
                      <button className="bt sec" style={{ alignSelf: 'flex-start', minHeight: 40, padding: '0 14px', borderRadius: 10, fontSize: 14, borderColor: '#B7DDE1' }}
                        onClick={() => { const t = { ...travas }; delete t[k]; setTravas(t); setAprovada(false) }}>Destravar</button>
                    </div>
                  )}
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8, paddingTop: 16, borderTop: '1px solid #EAECF0' }}>
                  <strong style={{ fontSize: 15, color: '#101828' }}>Horário de {quem} na semana toda</strong>
                  <span style={{ fontSize: 13.5, lineHeight: 1.5, color: '#667085' }}>Se {quem} não pode mais neste horário, mude aqui. Em branco, o programa escolhe.</span>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                    {campoSemana('Entrada', 'entrada', horaCampo(hs.horario.entrada))}
                    {campoSemana('Almoço às', 'almocoIni', horaCampo(hs.horario.almocoIni))}
                    {campoSemana('Almoço (min)', 'almocoMin', String(hs.horario.almocoMin))}
                  </div>
                  <span style={{ fontSize: 14, fontWeight: 600, color: '#0B3B45' }}>Saída calculada: {hora(hs.horario.entrada + D + hs.horario.almocoMin)}</span>
                </div>
              </aside>
            )}
          </div>
        </>
      )}
    </main>
  )
}
