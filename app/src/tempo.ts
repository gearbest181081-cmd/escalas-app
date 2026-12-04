const pad = (v: number) => String(v).padStart(2, '0')

/** Lê "07:36", "7h36", "8" etc. e devolve minutos desde 00:00, ou null se inválido. */
export function lerHora(s: string): number | null {
  const m = /^\s*(\d{1,2})\s*(?:[:hH]\s*(\d{1,2})?)?\s*$/.exec(String(s))
  if (!m) return null
  const h = +m[1]
  const mi = m[2] ? +m[2] : 0
  return h > 23 || mi > 59 ? null : h * 60 + mi
}

/** 07h36, 18h */
export function hora(m: number): string {
  const x = ((m % 1440) + 1440) % 1440
  return pad(Math.floor(x / 60)) + 'h' + (x % 60 ? pad(x % 60) : '')
}

/** 07:36 (para campos de formulário) */
export function horaCampo(m: number): string {
  const x = ((m % 1440) + 1440) % 1440
  return pad(Math.floor(x / 60)) + ':' + pad(x % 60)
}

/** 8h24, 42h */
export function duracao(m: number): string {
  return Math.floor(m / 60) + 'h' + (m % 60 ? pad(m % 60) : '')
}

export const DIAS = ['Seg 14', 'Ter 15', 'Qua 16', 'Qui 17', 'Sex 18', 'Sáb 19', 'Dom 20']
