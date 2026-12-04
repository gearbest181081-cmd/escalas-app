# Escalas

Programa para Windows que monta e administra escalas de trabalho, seguindo a jornada legal brasileira (EC 141/2026: 42 h semanais com 2 folgas, 40 h a partir de 16/12/2027).

Os alertas legais **orientam e nunca bloqueiam**: o gestor sempre decide.

## Estrutura

- `engine/`: motor em Python (regras legais versionadas por data, estilos de escala, validador de alertas e gerador automático de escalas).
- `docs/`: decisões e notas de arquitetura.
- `app/`: telas (Tauri + React), a criar na fase de telas.

## Rodar os testes do motor

```
cd engine
pip install -e ".[dev]"
pytest
```
