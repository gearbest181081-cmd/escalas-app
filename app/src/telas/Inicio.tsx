import { useAlertas } from '../hooks'
import type { TelaProps } from './tipos'

const Check = () => (
  <span style={{ flex: '0 0 28px', height: 28, borderRadius: '50%', background: '#D1FADF', color: '#05603A', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12l5 5 9-10" /></svg>
  </span>
)

export function Inicio({ ctx, ir }: TelaProps) {
  const { perfil } = ctx
  const alertas = useAlertas(perfil.escala, perfil.legal).filter((a) => !(a.id in perfil.aceitos))
  const cont = (n: string) => alertas.filter((a) => a.nivel === n).length
  const v = cont('violacao'), ac = cont('acordo'), av = cont('aviso')
  const partes = [
    v && `${v} ${v === 1 ? 'violação' : 'violações'}`,
    ac && `${ac} ${ac === 1 ? 'depende' : 'dependem'} de acordo`,
    av && `${av} ${av === 1 ? 'aviso' : 'avisos'}`,
  ].filter(Boolean) as string[]
  const texto = partes.length
    ? partes.length === 1 ? partes[0] + '.' : partes.slice(0, -1).join(', ') + ' e ' + partes[partes.length - 1] + '.'
    : 'Nenhum alerta aberto.'
  const n = perfil.config.pessoas.filter((p) => p.nome.trim()).length
  const passo = (t: string, d: string) => (
    <li style={{ display: 'flex', gap: 14, alignItems: 'flex-start' }}>
      <Check />
      <span style={{ fontSize: 15, lineHeight: 1.5, color: '#475467' }}><strong style={{ color: '#101828' }}>{t}</strong><br />{d}</span>
    </li>
  )
  return (
    <main className="main" style={{ gap: 28 }}>
      <header style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        <p style={{ margin: 0, fontSize: 15, fontWeight: 600, color: '#0B6E78' }}>{perfil.nome}</p>
        <h1 style={{ fontSize: 36, fontWeight: 800, color: '#0B3B45' }}>Escala de dezembro</h1>
        <p style={{ margin: 0, fontSize: 17, lineHeight: 1.55, color: '#475467', maxWidth: 640 }}>Aqui você monta a escala da sua equipe. O programa confere a lei por você e avisa quando algo estiver fora do previsto, mas a decisão final é sempre sua.</p>
      </header>
      <div className="row" style={{ alignItems: 'stretch' }}>
        <section className="cd" style={{ flex: '2 1 420px', padding: 28, display: 'flex', flexDirection: 'column', gap: 14, background: '#0B3B45', borderColor: '#0B3B45' }}>
          <span style={{ fontSize: 13, fontWeight: 600, letterSpacing: '.06em', textTransform: 'uppercase', color: '#9FD8DE' }}>Próximo passo</span>
          <h2 style={{ fontSize: 26, fontWeight: 800, color: '#fff' }}>Gerar a escala de 14 a 20 de dezembro</h2>
          <p style={{ margin: 0, fontSize: 16, lineHeight: 1.55, color: '#D0E7EA' }}>Digite só os nomes da equipe, com o horário preferido de cada pessoa se quiser. O programa sugere a escala respeitando a lei, e você ajusta o que precisar.</p>
          <div><button className="bt" style={{ background: '#fff', color: '#0B3B45' }} onClick={() => ir('gerar')}>Gerar escala automática</button></div>
        </section>
        <section className="cd" style={{ flex: '1 1 260px', padding: 28, display: 'flex', flexDirection: 'column', gap: 10 }}>
          <span className="cap">Alertas abertos</span>
          <span style={{ fontFamily: 'Manrope,sans-serif', fontSize: 56, fontWeight: 800, lineHeight: 1, color: '#101828' }}>{alertas.length}</span>
          <p style={{ margin: 0, fontSize: 15, lineHeight: 1.5, color: '#475467' }}>{texto}</p>
          <button className="lk" onClick={() => ir('alertas')}>Ver alertas e como resolver</button>
        </section>
      </div>
      <div className="row">
        <section className="cd" style={{ flex: '1 1 360px', padding: 28, display: 'flex', flexDirection: 'column', gap: 18 }}>
          <h2 style={{ fontSize: 20, fontWeight: 800, color: '#0B3B45' }}>Primeiros passos</h2>
          <ol style={{ margin: 0, padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 14 }}>
            {passo('Cadastre sua equipe.', `${n} ${n === 1 ? 'pessoa cadastrada' : 'pessoas cadastradas'}, com cargo e carga horária.`)}
            {passo('Defina os turnos e a cobertura.', 'Quantas pessoas você precisa em cada horário.')}
            <li style={{ display: 'flex', gap: 14, alignItems: 'flex-start' }}>
              <span style={{ flex: '0 0 28px', height: 28, borderRadius: '50%', border: '2px solid #0B6E78', color: '#0B6E78', display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700, fontSize: 14 }}>3</span>
              <span style={{ fontSize: 15, lineHeight: 1.5, color: '#475467' }}><strong style={{ color: '#101828' }}>Gere e revise a escala.</strong><br />Confira os alertas e publique para a equipe.</span>
            </li>
          </ol>
        </section>
        <section className="cd" style={{ flex: '1 1 360px', padding: 28, display: 'flex', flexDirection: 'column', gap: 14 }}>
          <h2 style={{ fontSize: 20, fontWeight: 800, color: '#0B3B45' }}>Regra em vigor</h2>
          <p style={{ margin: 0, fontSize: 16, lineHeight: 1.55, color: '#475467' }}><strong style={{ color: '#101828' }}>42 horas por semana e 2 folgas semanais</strong>, a partir de 16/12/2026 (Emenda Constitucional 141). Em 16/12/2027, o limite passa para 40 horas. O programa troca sozinho na data certa.</p>
          <button className="lk" onClick={() => ir('perfil')}>Ver ou ajustar o perfil legal</button>
        </section>
      </div>
    </main>
  )
}
