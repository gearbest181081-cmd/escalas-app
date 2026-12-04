import { useState } from 'react'
import { useAlertas } from '../hooks'
import type { TelaProps } from './tipos'

const NIVEL = {
  violacao: { rotulo: 'Violação', bg: '#FEE4E2', fg: '#912018' },
  acordo: { rotulo: 'Depende de acordo', bg: '#FEF0C7', fg: '#93370D' },
  aviso: { rotulo: 'Aviso', bg: '#D1E9FF', fg: '#194185' },
  aceito: { rotulo: 'Aceito', bg: '#D1FADF', fg: '#05603A' },
}
const ORDEM = { violacao: 0, acordo: 1, aviso: 2 }

const Bloco = ({ t, children, cor = '#475467' }: { t: string; children: string; cor?: string }) => (
  <div>
    <strong style={{ fontSize: 13, letterSpacing: '.06em', textTransform: 'uppercase', color: '#667085' }}>{t}</strong>
    <p style={{ margin: '6px 0 0', fontSize: 15.5, lineHeight: 1.55, color: cor }}>{children}</p>
  </div>
)

export function Alertas({ ctx }: TelaProps) {
  const { perfil, atualizar } = ctx
  const lista = [...useAlertas(perfil.escala, perfil.legal)].sort((a, b) => ORDEM[a.nivel] - ORDEM[b.nivel])
  const [aberto, setAberto] = useState('')
  const aceitos = perfil.aceitos
  const nAc = lista.filter((a) => a.id in aceitos).length
  const [just, setJust] = useState<Record<string, string>>({})

  const alternar = (id: string) => {
    const novo = { ...aceitos }
    if (id in novo) delete novo[id]
    else novo[id] = just[id] ?? ''
    atualizar({ aceitos: novo })
  }

  return (
    <main className="main">
      <header style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 680 }}>
        <span className="eyebrow">{perfil.nome}</span>
        <h1 style={{ fontSize: 32, fontWeight: 800, color: '#0B3B45' }}>Alertas da escala</h1>
        <p className="lead">Os alertas explicam o que está fora do previsto em lei e como resolver. Eles orientam, mas nunca impedem você de salvar. Se decidir manter, aceite com uma justificativa e ela fica registrada.</p>
        <p style={{ margin: 0, fontSize: 15, fontWeight: 600, color: '#0B6E78' }}>{lista.length - nAc} abertos · {nAc} aceitos com justificativa</p>
      </header>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 14, maxWidth: 820 }}>
        {lista.length === 0 && <div style={{ padding: '16px 20px', borderRadius: 14, background: '#ECFDF3', border: '1px solid #A6F4C5', fontSize: 15, fontWeight: 600, color: '#05603A' }}>Nenhum alerta nesta escala.</div>}
        {lista.map((a) => {
          const feito = a.id in aceitos
          const n = feito ? NIVEL.aceito : NIVEL[a.nivel]
          const isOpen = aberto === a.id
          return (
            <section key={a.id} className="cd" style={{ overflow: 'hidden' }}>
              <button onClick={() => setAberto(isOpen ? '' : a.id)} aria-expanded={isOpen}
                style={{ width: '100%', boxSizing: 'border-box', display: 'flex', flexWrap: 'wrap', gap: '10px 14px', alignItems: 'center', padding: '18px 22px', background: 'transparent', border: 0, textAlign: 'left', cursor: 'pointer', minHeight: 64 }}>
                <span className="pill" style={{ background: n.bg, color: n.fg }}>{n.rotulo}</span>
                <span style={{ flex: '1 1 240px', fontSize: 16, fontWeight: 600, color: '#101828' }}>{a.titulo}</span>
                <span style={{ fontSize: 14, color: '#667085' }}>{a.id.split('-')[0]}</span>
              </button>
              {isOpen && (
                <div style={{ padding: '0 22px 22px', display: 'flex', flexDirection: 'column', gap: 14, borderTop: '1px solid #EAECF0' }}>
                  <div style={{ paddingTop: 16 }}><Bloco t="O que aconteceu" cor="#101828">{a.o_que}</Bloco></div>
                  <Bloco t="Por que importa">{a.por_que}</Bloco>
                  <div style={{ padding: 14, borderRadius: 12, background: '#ECFDF3', color: '#05603A' }}>
                    <strong style={{ fontSize: 13, letterSpacing: '.06em', textTransform: 'uppercase' }}>Como resolver</strong>
                    <p style={{ margin: '6px 0 0', fontSize: 15.5, lineHeight: 1.55 }}>{a.como_resolver}</p>
                  </div>
                  {feito ? (
                    aceitos[a.id] && <p style={{ margin: 0, fontSize: 14.5, color: '#475467' }}>Justificativa registrada: {aceitos[a.id]}</p>
                  ) : (
                    <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 14, fontWeight: 600, color: '#475467' }}>
                      Quer manter assim? Explique o motivo (opcional)
                      <textarea rows={2} value={just[a.id] ?? ''} onChange={(e) => setJust({ ...just, [a.id]: e.target.value })}
                        style={{ fontFamily: 'inherit', fontSize: 15, padding: '10px 12px', borderRadius: 10, border: '1px solid #D0D5DD', resize: 'vertical' }} />
                    </label>
                  )}
                  <div>
                    <button onClick={() => alternar(a.id)} className={feito ? 'bt sec' : 'bt'}>{feito ? 'Desfazer aceite' : 'Aceitar e manter assim'}</button>
                  </div>
                </div>
              )}
            </section>
          )
        })}
      </div>
    </main>
  )
}
