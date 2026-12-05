# Escalas

Programa para Windows que monta e administra escalas de trabalho, seguindo a jornada legal brasileira (EC 141/2026: 42 h semanais com 2 folgas, 40 h a partir de 16/12/2027).

Os alertas legais **orientam e nunca bloqueiam**: o gestor sempre decide.

## Estrutura

- `engine/`: motor em Python (regras legais versionadas por data, estilos de escala, validador de alertas e gerador automático de escalas).
- `docs/`: decisões e notas de arquitetura.
- `app/`: telas (React + Vite) e o shell Tauri v2 em `app/src-tauri`.

## Rodar os testes do motor

```
cd engine
pip install -e ".[dev]"
pytest
```

## Ligação app <-> motor

- Contrato JSON do motor: `docs/contrato-motor.md` (`python -m escalas.cli generate|validate`).
- No navegador (`npm run dev` em `app/`) o app usa o motor simulado (`app/src/motor.ts`). Dentro do Tauri (`window.__TAURI__`), `app/src/api.ts` chama os comandos `gerar_escala` e `validar`, que executam o motor Python.
- Desenvolvimento no Tauri: `cd app && npm run tauri dev`. Sem sidecar, o `main.rs` roda `python -m escalas.cli` em `engine/` (variáveis opcionais: `ESCALAS_PYTHON`, `ESCALAS_ENGINE_DIR`, `ESCALAS_MOTOR`).
- Instalador Windows (passo a passo completo em docs/instalador-windows.md): no PowerShell, `.\engine\build_sidecar.ps1` (PyInstaller gera `app\src-tauri\binaries\motor-x86_64-pc-windows-msvc.exe`) e depois `cd app; npm run tauri build`. O Tauri copia o sidecar como `motor.exe` ao lado do executável; o `main.rs` o encontra ali.
