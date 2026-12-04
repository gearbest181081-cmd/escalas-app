// Camada de acesso ao motor de escalas. Hoje chama o motor SIMULADO (motor.ts,
// roda no navegador). Para ligar ao motor Python via Tauri, basta trocar o
// corpo destas funções por `invoke('gerar_escala', ...)` / `invoke('validar', ...)`.
// As assinaturas já são assíncronas por esse motivo.
import { gerar, validar as validarSimulado } from './motor'
import type { Alerta, Escala, ParamsEscala, PerfilLegal } from './motor'

export type { Alerta, Escala, ParamsEscala, PerfilLegal }

export async function gerarEscala(params: ParamsEscala): Promise<Escala> {
  return gerar(params)
}

export async function validar(escala: Escala, legal: PerfilLegal): Promise<Alerta[]> {
  return validarSimulado(escala, legal)
}
