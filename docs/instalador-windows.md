# Gerar o instalador no Windows (passo a passo)

Faça uma vez, num PC com Windows 10 ou 11.

1. Instale (aceite as opções padrão):
   - Python 3.11 ou mais novo (marque "Add python.exe to PATH"): python.org
   - Node.js 22 LTS: nodejs.org
   - Rust (rustup): rustup.rs
   - "Ferramentas de Build do Visual Studio" com a carga "Desenvolvimento para desktop com C++"
   - Git: git-scm.com
2. Abra o PowerShell e baixe o projeto:
   `git clone https://github.com/gearbest181081-cmd/escalas-app.git`
   `cd escalas-app`
3. Empacote o motor (Python vira `motor.exe`):
   `.\engine\build_sidecar.ps1`
4. Gere o instalador:
   `cd app`
   `npm install`
   `npm run tauri build`
5. O instalador fica em `app\src-tauri\target\release\bundle\msi\` (arquivo .msi) e em `...\bundle\nsis\` (.exe). Instale e abra o programa.
6. Teste: Gerar escala com 6 nomes, mínimo 3 por dia, e veja o resultado do gerador.

Se o Windows avisar "editor desconhecido", é porque o instalador ainda não tem certificado de assinatura (necessário só para vender).
