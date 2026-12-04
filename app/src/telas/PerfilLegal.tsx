import type { ReactNode } from 'react'
import { useState } from 'react'
import type { PerfilLegal } from '../api'
import type { TelaProps } from './tipos'

interface Msg { tag: string; bg: string; bd: string; tbg: string; tfg: string; titulo: string; texto: string }
const OK = { bg: '#ECFDF3', bd: '#A6F4C5', tbg: '#D1FADF', tfg: '#05603A' }

function mensagem(l: PerfilLegal): Msg {
  if (l.diario > 8 && !l.normaColetiva)
    return { tag: 'Depende de acordo · J02', bg: '#FFFAEB', bd: '#FEDF89', tbg: '#FEF0C7', tfg: '#93370D', titulo: `Dias de ${l.diario} horas só valem com acordo`, texto: 'Mais de 8 horas por dia exige acordo de compensação ou norma coletiva. Você pode salvar assim mesmo: o programa vai manter o alerta nas escalas.' }
  if (l.diario > 8)
    return { tag: 'Dentro da lei', ...OK, titulo: 'Norma coletiva cadastrada', texto: `Dias de até ${l.diario} horas ficam permitidos, desde que a semana respeite o limite de ${l.semanal} horas.` }
  if (l.semanal === 40)
    return { tag: 'Aviso', bg: '#EFF8FF', bd: '#B2DDFF', tbg: '#D1E9FF', tfg: '#194185', titulo: 'Você adiantou as 40 horas', texto: 'Isso é permitido e favorece o funcionário. A lei só exige 40 horas a partir de 16/12/2027.' }
  return { tag: 'Dentro da lei', ...OK, titulo: 'Seu perfil segue a lei', texto: 'Até 42 horas por semana e dias de até 8 horas. Nenhum alerta será gerado por estes limites.' }
}

const Op = ({ ativo, onClick, children, w }: { ativo: boolean; onClick: () => void; children: ReactNode; w: number }) => (
  <button className="opt" aria-pressed={ativo} onClick={onClick} style={{ minWidth: w, padding: 0 }}>{children}</button>
)
const H = ({ children }: { children: string }) => <h2 style={{ fontSize: 18, fontWeight: 800, color: '#101828' }}>{children}</h2>

export function PerfilLegalTela({ ctx }: TelaProps) {
  const { perfil, atualizar } = ctx
  const [l, setL] = useState<PerfilLegal>(perfil.legal)
  const [salvo, setSalvo] = useState(false)
  const m = mensagem(l)
  const mud = (patch: Partial<PerfilLegal>) => { setL({ ...l, ...patch }); setSalvo(false) }
  return (
    <main className="main">
      <header style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 680 }}>
        <span className="eyebrow">{perfil.nome}</span>
        <h1 style={{ fontSize: 32, fontWeight: 800, color: '#0B3B45' }}>Perfil legal</h1>
        <p className="lead">Aqui ficam os limites que o programa usa para conferir a escala. Já vem preenchido com a lei. Você pode mudar o que precisar, e o programa só avisa quando algo sair do previsto: salvar nunca é bloqueado.</p>
      </header>
      <div className="row" style={{ maxWidth: 1000 }}>
        <section className="cd" style={{ flex: '3 1 460px', padding: 28, display: 'flex', flexDirection: 'column', gap: 28 }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <H>Limite semanal</H>
            <p className="hint" style={{ margin: 0 }}>Valor da lei: 42 horas até 15/12/2027 e 40 horas depois. O programa troca sozinho; escolha 40 só se quiser adiantar.</p>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <Op w={96} ativo={l.semanal === 42} onClick={() => mud({ semanal: 42 })}>42 horas</Op>
              <Op w={96} ativo={l.semanal === 40} onClick={() => mud({ semanal: 40 })}>40 horas</Op>
            </div>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <H>Limite diário</H>
            <p className="hint" style={{ margin: 0 }}>Valor da lei: 8 horas por dia.</p>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {([8, 9, 10] as const).map((d) => <Op key={d} w={80} ativo={l.diario === d} onClick={() => mud({ diario: d })}>{d} h</Op>)}
            </div>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <H>Norma coletiva</H>
            <p className="hint" style={{ margin: 0 }}>Marque se o seu estabelecimento tem convenção ou acordo coletivo que permita dias mais longos ou compensação de folgas.</p>
            <div><button className="opt" aria-pressed={l.normaColetiva} onClick={() => mud({ normaColetiva: !l.normaColetiva })}>{l.normaColetiva ? 'Norma coletiva cadastrada' : 'Tenho norma coletiva'}</button></div>
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px 28px', padding: 16, borderRadius: 12, background: '#F4F5F7', fontSize: 14.5, color: '#475467' }}>
            <span>Hora extra: até <strong style={{ color: '#101828' }}>2 h por dia</strong></span>
            <span>Divisor da hora: <strong style={{ color: '#101828' }}>{l.semanal === 42 ? 210 : 200}</strong> (calculado)</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap' }}>
            <button className="bt" style={{ padding: '0 24px' }} onClick={() => { atualizar({ legal: l }); setSalvo(true) }}>Salvar perfil</button>
            {salvo && <span role="status" style={{ fontSize: 14.5, fontWeight: 600, color: '#05603A' }}>Perfil salvo.</span>}
          </div>
        </section>
        <aside style={{ flex: '2 1 300px', display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div style={{ padding: 20, borderRadius: 16, display: 'flex', flexDirection: 'column', gap: 8, border: `1px solid ${m.bd}`, background: m.bg }}>
            <span className="pill" style={{ alignSelf: 'flex-start', background: m.tbg, color: m.tfg }}>{m.tag}</span>
            <strong style={{ fontSize: 16, color: '#101828' }}>{m.titulo}</strong>
            <span style={{ fontSize: 14.5, lineHeight: 1.55, color: '#475467' }}>{m.texto}</span>
          </div>
          <div className="cd" style={{ padding: 20, display: 'flex', flexDirection: 'column', gap: 8 }}>
            <strong style={{ fontSize: 15, color: '#0B3B45' }}>Como funcionam os alertas</strong>
            <span style={{ fontSize: 14.5, lineHeight: 1.55, color: '#475467' }}>Vermelho: contraria a lei. Amarelo: só vale com acordo. Azul: aviso, não é ilegal. Em todos os casos você decide se mantém.</span>
          </div>
        </aside>
      </div>
    </main>
  )
}
