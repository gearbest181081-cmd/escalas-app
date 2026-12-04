import type { ReactNode } from 'react'
import type { Contexto } from './dados'

export type Pagina = 'inicio' | 'gerar' | 'calendario' | 'alertas' | 'perfil'

const Ico = ({ children }: { children: ReactNode }) => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {children}
  </svg>
)

const ITENS: { id: Pagina; nome: string; destaque?: boolean; icone: ReactNode }[] = [
  { id: 'inicio', nome: 'Início', icone: <path d="M3 11l9-8 9 8M5 10v10h14V10" /> },
  { id: 'gerar', nome: 'Gerar escala', destaque: true, icone: <path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z" /> },
  { id: 'calendario', nome: 'Calendário', icone: <><rect x="3" y="5" width="18" height="16" rx="3" /><path d="M3 10h18M8 3v4M16 3v4" /></> },
  { id: 'alertas', nome: 'Alertas', icone: <path d="M12 3l10 18H2zM12 10v5M12 18h.01" /> },
  { id: 'perfil', nome: 'Perfil legal', icone: <><path d="M4 7h10M18 7h2M4 17h2M10 17h10" /><circle cx="16" cy="7" r="2" /><circle cx="8" cy="17" r="2" /></> },
]

export function Sidebar({ pagina, ir, ctx }: { pagina: Pagina; ir: (p: Pagina) => void; ctx: Contexto }) {
  const { dados, trocar, adicionar } = ctx
  return (
    <aside className="side">
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '0 8px' }}>
        <div style={{ width: 36, height: 36, borderRadius: 10, background: '#0B3B45', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M4 8h16M4 12h10M4 16h13" /></svg>
        </div>
        <h2 style={{ fontSize: 20, fontWeight: 800, color: '#0B3B45' }}>Escala</h2>
      </div>
      <nav aria-label="Principal" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        {ITENS.map((it) => (
          <button
            key={it.id}
            className={'nv' + (it.destaque ? ' gn' : '') + (pagina === it.id ? ' on' : '')}
            aria-current={pagina === it.id ? 'page' : undefined}
            onClick={() => ir(it.id)}
          >
            <Ico>{it.icone}</Ico>
            {it.nome}
          </button>
        ))}
      </nav>
      <div style={{ marginTop: 'auto', position: 'sticky', bottom: 0, zIndex: 5, display: 'flex', flexDirection: 'column', gap: 8, background: '#fff', padding: '14px 0 16px', boxShadow: '0 -14px 14px -10px rgba(16,24,40,.08)' }}>
        <span style={{ fontSize: 12.5, fontWeight: 600, letterSpacing: '.06em', textTransform: 'uppercase', color: '#667085', padding: '0 6px' }}>Perfis</span>
        {dados.perfis.map((p) => {
          const ativo = p.id === dados.ativo
          const n = p.config.pessoas.filter((x) => x.nome.trim()).length
          return (
            <button key={p.id} onClick={() => trocar(p.id)} aria-pressed={ativo}
              style={{ display: 'flex', alignItems: 'center', gap: 10, minHeight: 56, padding: '8px 10px', borderRadius: 12, cursor: 'pointer', textAlign: 'left', border: `1px solid ${ativo ? '#0B6E78' : '#E4E6EB'}`, background: ativo ? '#E6F4F5' : '#fff' }}>
              <span aria-hidden="true" style={{ flex: '0 0 34px', height: 34, borderRadius: 10, background: p.cor, color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 13, fontWeight: 700 }}>{p.ini}</span>
              <span style={{ display: 'flex', flexDirection: 'column', minWidth: 0 }}>
                <span style={{ fontSize: 14.5, fontWeight: 600, color: '#101828' }}>{p.nome}</span>
                <span style={{ fontSize: 12.5, color: '#667085' }}>{n} {n === 1 ? 'pessoa' : 'pessoas'}</span>
              </span>
            </button>
          )
        })}
        <button
          onClick={() => {
            const nome = window.prompt('Nome do novo estabelecimento')
            if (nome && nome.trim()) adicionar(nome.trim())
          }}
          style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8, minHeight: 44, borderRadius: 12, fontSize: 14.5, fontWeight: 600, color: '#0B6E78', background: 'transparent', border: '1.5px dashed #98A2B3', cursor: 'pointer' }}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
          Novo perfil
        </button>
      </div>
    </aside>
  )
}
