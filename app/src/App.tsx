import { useState } from 'react'
import { useDados } from './dados'
import { Sidebar } from './Sidebar'
import type { Pagina } from './Sidebar'
import { Inicio } from './telas/Inicio'
import { Gerar } from './telas/Gerar'
import { Calendario } from './telas/Calendario'
import { Alertas } from './telas/Alertas'
import { PerfilLegalTela } from './telas/PerfilLegal'

export default function App() {
  const [pagina, setPagina] = useState<Pagina>('inicio')
  const ctx = useDados()
  const { perfil } = ctx
  // `key` reinicia o estado local de cada tela ao trocar de perfil.
  const props = { ctx, ir: setPagina }
  return (
    <div className="app">
      <Sidebar pagina={pagina} ir={setPagina} ctx={ctx} />
      {pagina === 'inicio' && <Inicio key={perfil.id} {...props} />}
      {pagina === 'gerar' && <Gerar key={perfil.id} {...props} />}
      {pagina === 'calendario' && <Calendario key={perfil.id} {...props} />}
      {pagina === 'alertas' && <Alertas key={perfil.id} {...props} />}
      {pagina === 'perfil' && <PerfilLegalTela key={perfil.id} {...props} />}
    </div>
  )
}
