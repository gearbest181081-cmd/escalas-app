// Evita a janela de console extra no Windows em release.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::env;
use std::io::Write;
use std::path::PathBuf;
use std::process::{Command, Stdio};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

/// Onde está o motor. Em produção, o sidecar `motor` (PyInstaller) fica ao lado do executável do app
/// (o Tauri copia `binaries/motor-<triple>.exe` como `motor.exe`). Em desenvolvimento, usa
/// `python -m escalas.cli` dentro de `engine/` (ou o que estiver em ESCALAS_MOTOR / ESCALAS_PYTHON).
fn comando_motor(subcomando: &str) -> Result<Command, String> {
    if let Ok(exe) = env::var("ESCALAS_MOTOR") {
        let mut c = Command::new(exe);
        c.arg(subcomando);
        return Ok(c);
    }
    if let Ok(atual) = env::current_exe() {
        if let Some(pasta) = atual.parent() {
            let nome = if cfg!(windows) { "motor.exe" } else { "motor" };
            let sidecar: PathBuf = pasta.join(nome);
            if sidecar.exists() {
                let mut c = Command::new(sidecar);
                c.arg(subcomando);
                return Ok(c);
            }
        }
    }
    // desenvolvimento: Python do sistema com o pacote escalas
    let python = env::var("ESCALAS_PYTHON").unwrap_or_else(|_| if cfg!(windows) { "python".into() } else { "python3".into() });
    let engine = env::var("ESCALAS_ENGINE_DIR").unwrap_or_else(|_| concat!(env!("CARGO_MANIFEST_DIR"), "/../../engine").into());
    let mut c = Command::new(python);
    c.args(["-m", "escalas.cli", subcomando]).current_dir(engine);
    Ok(c)
}

/// Executa o motor com `entrada` (JSON) no stdin e devolve o JSON do stdout, sem interpretar.
/// O motor sempre responde JSON (`{"ok": false, ...}` em erro); só falha aqui se não der para rodar.
fn executar(subcomando: &str, entrada: &str) -> Result<serde_json::Value, String> {
    let mut cmd = comando_motor(subcomando)?;
    cmd.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped());
    #[cfg(windows)]
    cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    let mut filho = cmd.spawn().map_err(|e| format!("Não foi possível iniciar o motor de escalas: {e}"))?;
    filho
        .stdin
        .take()
        .ok_or("Sem stdin no motor.")?
        .write_all(entrada.as_bytes())
        .map_err(|e| format!("Falha ao enviar dados ao motor: {e}"))?;
    let saida = filho.wait_with_output().map_err(|e| format!("Falha ao esperar o motor: {e}"))?;
    let texto = String::from_utf8_lossy(&saida.stdout);
    serde_json::from_str(texto.trim()).map_err(|_| {
        format!(
            "O motor não devolveu JSON válido (código {:?}). {}",
            saida.status.code(),
            String::from_utf8_lossy(&saida.stderr).trim()
        )
    })
}

// Os comandos rodam em thread separada (async) para não travar a janela durante a geração.
#[tauri::command]
async fn gerar_escala(pedido: serde_json::Value) -> Result<serde_json::Value, String> {
    tauri::async_runtime::spawn_blocking(move || executar("generate", &pedido.to_string()))
        .await
        .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn validar(pedido: serde_json::Value) -> Result<serde_json::Value, String> {
    tauri::async_runtime::spawn_blocking(move || executar("validate", &pedido.to_string()))
        .await
        .map_err(|e| e.to_string())?
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![gerar_escala, validar])
        .run(tauri::generate_context!())
        .expect("erro ao iniciar o aplicativo Escalas");
}
