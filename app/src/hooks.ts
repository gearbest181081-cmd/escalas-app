import { useEffect, useState } from 'react'
import { validar } from './api'
import type { Alerta, Escala, PerfilLegal } from './api'

export function useAlertas(escala: Escala | null, legal: PerfilLegal): Alerta[] {
  const [alertas, setAlertas] = useState<Alerta[]>([])
  useEffect(() => {
    if (!escala) return
    let vivo = true
    validar(escala, legal).then((a) => vivo && setAlertas(a))
    return () => {
      vivo = false
    }
  }, [escala, legal])
  return alertas
}
