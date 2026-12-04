import type { Contexto } from '../dados'
import type { Pagina } from '../Sidebar'

export interface TelaProps {
  ctx: Contexto
  ir: (p: Pagina) => void
}
