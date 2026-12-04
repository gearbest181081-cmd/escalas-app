// Módulo de dados: estado do app persistido em localStorage.
// Quando houver backend (Tauri), troque load/save por chamadas ao disco/banco.
import { useCallback, useEffect, useState } from 'react'
import { gerar } from './motor'
import type { Escala, Estilo, PerfilLegal, PessoaCfg } from './motor'

export interface Perfil {
  id: string
  nome: string
  ini: string
  cor: string
  config: { pessoas: PessoaCfg[]; estilo: Estilo; semanal: number; minimo: number }
  legal: PerfilLegal
  escala: Escala
  /** ids de alertas aceitos, com a justificativa (pode ser vazia) */
  aceitos: Record<string, string>
}

export interface Dados {
  ativo: string
  perfis: Perfil[]
}

const CHAVE = 'escalas.v1'
const P = (nome: string, entrada = '', almocoIni = '', almocoMin = ''): PessoaCfg => ({ nome, entrada, almocoIni, almocoMin })

function novoPerfil(id: string, nome: string, cor: string, pessoas: PessoaCfg[], minimo: number): Perfil {
  const config = { pessoas, estilo: '5x2' as Estilo, semanal: 42, minimo }
  return {
    id,
    nome,
    ini: nome.split(' ').map((w) => w.charAt(0)).slice(-2).join('').toUpperCase(),
    cor,
    config,
    legal: { semanal: 42, diario: 8, normaColetiva: false },
    escala: gerar({ ...config, semente: 0, travas: {} }),
    aceitos: {},
  }
}

function padrao(): Dados {
  return {
    ativo: 'av',
    perfis: [
      novoPerfil('av', 'Loja Avenida', '#0B3B45', [
        P('Ana Souza', '07:36', '12:00', '120'), P('Bruno Lima'), P('Carla Mendes', '08:00', '11:00', '60'),
        P('Diego Rocha', '07:36', '10:00', '120'), P('Elisa Prado'), P('Fábio Nunes'),
      ], 3),
      novoPerfil('ma', 'Loja Maranata', '#8A4B08', [
        P('Gabriela Torres'), P('Hugo Matos'), P('Íris Campos'), P('João Pires'), P('Lívia Costa'),
      ], 3),
    ],
  }
}

function carregar(): Dados {
  try {
    const raw = localStorage.getItem(CHAVE)
    if (raw) {
      const d = JSON.parse(raw) as Dados
      if (Array.isArray(d.perfis) && d.perfis.length) return d
    }
  } catch {
    /* dados corrompidos: volta ao padrão */
  }
  return padrao()
}

export function useDados() {
  const [dados, setDados] = useState<Dados>(carregar)
  useEffect(() => {
    localStorage.setItem(CHAVE, JSON.stringify(dados))
  }, [dados])

  const perfil = dados.perfis.find((p) => p.id === dados.ativo) ?? dados.perfis[0]

  const atualizar = useCallback((patch: Partial<Perfil>) => {
    setDados((d) => ({ ...d, perfis: d.perfis.map((p) => (p.id === d.ativo ? { ...p, ...patch } : p)) }))
  }, [])
  const trocar = useCallback((id: string) => setDados((d) => ({ ...d, ativo: id })), [])
  const adicionar = useCallback((nome: string) => {
    setDados((d) => {
      const id = 'p' + Date.now()
      const cores = ['#0B6E78', '#8A4B08', '#5B3FA8', '#0B3B45']
      return { ativo: id, perfis: [...d.perfis, novoPerfil(id, nome, cores[d.perfis.length % cores.length], [], 3)] }
    })
  }, [])

  return { dados, perfil, atualizar, trocar, adicionar }
}
export type Contexto = ReturnType<typeof useDados>
