//! Engine sidecar bridge (ADR-0002): spawns `python -m ases_engine` and relays JSON Lines.
//! The shell holds no domain rules; it only builds the envelope and returns the engine's response.

use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Mutex;
use std::time::Duration;

pub const CONTRACT_VERSION: &str = "1.0";

#[derive(Clone, Debug)]
pub struct EngineConfig {
    pub python: PathBuf,
    pub engine_src: Option<PathBuf>,
    pub workspace: PathBuf,
}

impl EngineConfig {
    /// Resolution order: ASES_ENGINE_PYTHON / ASES_ENGINE_SRC env vars, then (debug builds only)
    /// the repository's `.venv` and `engine/src`. Release builds need the packaged engine (RNF-13).
    pub fn resolve(workspace: PathBuf) -> Result<Self, String> {
        if let Ok(python) = std::env::var("ASES_ENGINE_PYTHON") {
            return Ok(Self {
                python: PathBuf::from(python),
                engine_src: std::env::var("ASES_ENGINE_SRC").ok().map(PathBuf::from),
                workspace,
            });
        }
        #[cfg(debug_assertions)]
        {
            let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..").join("..");
            let python = if cfg!(windows) {
                root.join(".venv").join("Scripts").join("python.exe")
            } else {
                root.join(".venv").join("bin").join("python")
            };
            let src = root.join("engine").join("src");
            if python.is_file() && src.is_dir() {
                return Ok(Self { python, engine_src: Some(src), workspace });
            }
        }
        Err("Motor de cálculo no disponible: falta el motor empaquetado (RNF-13, pendiente) \
             o las variables ASES_ENGINE_PYTHON / ASES_ENGINE_SRC."
            .to_string())
    }
}

struct Process {
    child: Child,
    stdin: Option<ChildStdin>,
    stdout: BufReader<ChildStdout>,
}

impl Drop for Process {
    fn drop(&mut self) {
        // Closing stdin ends the engine's read loop so it closes the database cleanly. This is the
        // primary shutdown path. kill() below is a last resort and, in development, only reaches the
        // venv launcher (python.exe in .venv\Scripts starts the real interpreter as a child).
        // The packaged engine (RNF-13) will be a single process. [PENDIENTE]
        self.stdin.take();
        for _ in 0..40 {
            if let Ok(Some(_)) = self.child.try_wait() {
                return;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

pub struct Engine {
    config: Result<EngineConfig, String>,
    process: Mutex<Option<Process>>,
    next_id: AtomicU64,
}

impl Engine {
    pub fn new(config: Result<EngineConfig, String>) -> Self {
        Self { config, process: Mutex::new(None), next_id: AtomicU64::new(1) }
    }

    fn spawn(config: &EngineConfig) -> Result<Process, String> {
        std::fs::create_dir_all(&config.workspace)
            .map_err(|e| format!("No se pudo crear la carpeta de datos: {e}"))?;
        let mut cmd = Command::new(&config.python);
        cmd.arg("-m")
            .arg("ases_engine")
            .arg("--workspace")
            .arg(&config.workspace)
            .env("PYTHONIOENCODING", "utf-8")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::inherit());
        if let Some(src) = &config.engine_src {
            cmd.env("PYTHONPATH", src);
        }
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }
        let mut child = cmd.spawn().map_err(|e| format!("No se pudo iniciar el motor: {e}"))?;
        let stdin = child.stdin.take().ok_or("Motor sin stdin")?;
        let stdout = child.stdout.take().ok_or("Motor sin stdout")?;
        Ok(Process { child, stdin: Some(stdin), stdout: BufReader::new(stdout) })
    }

    fn roundtrip(process: &mut Process, line: &str, request_id: &str) -> Result<Value, String> {
        let stdin = process.stdin.as_mut().ok_or("Motor cerrado")?;
        stdin
            .write_all(line.as_bytes())
            .and_then(|_| stdin.write_all(b"\n"))
            .and_then(|_| stdin.flush())
            .map_err(|e| format!("No se pudo enviar la petición al motor: {e}"))?;
        let mut reply = String::new();
        let read = process
            .stdout
            .read_line(&mut reply)
            .map_err(|e| format!("No se pudo leer la respuesta del motor: {e}"))?;
        if read == 0 {
            return Err("El motor se cerró inesperadamente.".to_string());
        }
        let response: Value = serde_json::from_str(&reply)
            .map_err(|e| format!("Respuesta del motor no es JSON válido: {e}"))?;
        if response.get("request_id").and_then(Value::as_str) != Some(request_id) {
            return Err("Respuesta del motor fuera de secuencia.".to_string());
        }
        Ok(response)
    }

    /// Send one request and return the engine's response envelope unchanged.
    /// No automatic retry: if the engine died after committing, a retry could duplicate a write.
    /// The next request respawns the engine.
    pub fn request(&self, command: &str, params: Value) -> Result<Value, String> {
        let config = self.config.as_ref().map_err(Clone::clone)?;
        let request_id = format!("ui-{}", self.next_id.fetch_add(1, Ordering::Relaxed));
        let line = json!({
            "contract_version": CONTRACT_VERSION,
            "request_id": request_id,
            "command": command,
            "params": params,
        })
        .to_string();
        let mut guard = self.process.lock().map_err(|_| "Estado del motor corrupto".to_string())?;
        if guard.is_none() {
            *guard = Some(Self::spawn(config)?);
        }
        let result = Self::roundtrip(guard.as_mut().expect("spawned above"), &line, &request_id);
        if result.is_err() {
            *guard = None; // drop (and stop) the broken process
        }
        result
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp_workspace(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("ases-shell-test-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        dir
    }

    #[test]
    fn creates_and_lists_a_project_through_the_real_engine() {
        let ws = temp_workspace("roundtrip");
        let engine = Engine::new(EngineConfig::resolve(ws.clone()));
        let created = engine
            .request("project.create", json!({"name": "Casa Ñame", "client": {"name": "Cliente"}}))
            .expect("engine reachable");
        assert_eq!(created["status"], "ok", "{created}");
        assert_eq!(created["data"]["name"], "Casa Ñame");
        let listed = engine.request("project.list", json!({})).unwrap();
        assert_eq!(listed["data"]["projects"].as_array().unwrap().len(), 1);
        drop(engine);
        let _ = std::fs::remove_dir_all(ws);
    }

    #[test]
    fn engine_errors_are_returned_as_error_envelopes_not_as_success() {
        let ws = temp_workspace("errors");
        let engine = Engine::new(EngineConfig::resolve(ws.clone()));
        let response = engine.request("project.create", json!({"name": ""})).unwrap();
        assert_eq!(response["status"], "error");
        assert_eq!(response["error"]["code"], "invalid_params");
        assert!(response.get("data").is_none());
        drop(engine);
        let _ = std::fs::remove_dir_all(ws);
    }

    #[test]
    fn missing_engine_is_reported_not_faked() {
        let engine = Engine::new(Err("sin motor".to_string()));
        assert_eq!(engine.request("project.list", json!({})).unwrap_err(), "sin motor");
    }

    #[test]
    fn a_dead_engine_is_respawned_on_the_next_request() {
        let ws = temp_workspace("respawn");
        let engine = Engine::new(EngineConfig::resolve(ws.clone()));
        engine.request("project.list", json!({})).unwrap();
        {
            // Make the engine exit: closing stdin ends its read loop. (child.kill() is not used here:
            // the venv's python.exe on Windows is a launcher, and killing it leaves the real
            // interpreter alive and still answering.)
            let mut guard = engine.process.lock().unwrap();
            let process = guard.as_mut().unwrap();
            process.stdin.take();
            process.child.wait().unwrap();
        }
        assert!(engine.request("project.list", json!({})).is_err());
        assert_eq!(engine.request("project.list", json!({})).unwrap()["status"], "ok");
        drop(engine);
        let _ = std::fs::remove_dir_all(ws);
    }
}
