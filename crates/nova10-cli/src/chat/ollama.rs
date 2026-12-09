// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/chat/ollama.rs
// Amac: Sabit Ollama adaptorunun host tarafindan kontrollu calistirilmasi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Explicit trusted interpreter, bounded pipes, deadline, no dispatch
// Bagimli Oldugu Katman: CLI | Intelligence

use std::{
    io::{Read, Write},
    path::Path,
    process::{Child, Command, Stdio},
    sync::mpsc,
    thread,
    time::{Duration, Instant},
};

const ADAPTER: &str = include_str!("ollama.py");
const MAX_RESPONSE_BYTES: usize = 16_384;
const MAX_SUPPORTED_MODELS: usize = 120;
const MODELS_HEADER: &str = "NOVA10-MODELS/1\n";
const TIMEOUT: Duration = Duration::from_secs(120);
const CLEANUP_TIMEOUT: Duration = Duration::from_secs(5);
const POLL_INTERVAL: Duration = Duration::from_millis(10);

#[derive(Debug, PartialEq, Eq)]
pub enum OllamaError {
    InvalidConfiguration,
    Spawn,
    Communication,
    Deadline,
    Provider,
    InvalidResponse,
    Cleanup,
}

pub(super) fn valid_model(model: &str) -> bool {
    let Some((name, tag)) = model.split_once(':') else {
        return false;
    };
    fn component(value: &str) -> bool {
        !value.is_empty()
            && value.len() <= 64
            && value.as_bytes()[0].is_ascii_alphanumeric()
            && value
                .bytes()
                .all(|byte| byte.is_ascii_alphanumeric() || b"_.-".contains(&byte))
    }
    component(name) && component(tag) && !model.to_ascii_lowercase().contains("cloud")
}

fn response_text(bytes: Vec<u8>) -> Result<String, OllamaError> {
    if bytes.len() > MAX_RESPONSE_BYTES {
        return Err(OllamaError::InvalidResponse);
    }
    let text = String::from_utf8(bytes).map_err(|_| OllamaError::InvalidResponse)?;
    if text.trim().is_empty()
        || text
            .chars()
            .any(|character| character.is_control() && !matches!(character, '\n' | '\t'))
    {
        return Err(OllamaError::InvalidResponse);
    }
    Ok(text)
}

fn cleanup(child: &mut Child) -> Result<(), OllamaError> {
    if child
        .try_wait()
        .map_err(|_| OllamaError::Cleanup)?
        .is_some()
    {
        return Ok(());
    }
    if child.kill().is_err()
        && child
            .try_wait()
            .map_err(|_| OllamaError::Cleanup)?
            .is_none()
    {
        return Err(OllamaError::Cleanup);
    }
    let started = Instant::now();
    loop {
        if child
            .try_wait()
            .map_err(|_| OllamaError::Cleanup)?
            .is_some()
        {
            return Ok(());
        }
        if started.elapsed() >= CLEANUP_TIMEOUT {
            return Err(OllamaError::Cleanup);
        }
        thread::sleep(POLL_INTERVAL);
    }
}

// @dev-id NOVA10-CLI-002
// @purpose Explicit host-trusted Python ve sabit gomulu adaptor ile sohbet.
// @contract Trusted interpreter and local-only server; not sandbox qualification.
// No model-directed command, environment secrets, shell or dynamic adapter.
pub fn chat(python: &Path, model: &str, frame: Vec<u8>) -> Result<String, OllamaError> {
    if !valid_model(model) {
        return Err(OllamaError::InvalidConfiguration);
    }
    run_adapter(python, model, frame)
}

// @dev-id NOVA10-CLI-007
// @purpose Host-selected read-only model inventory.
// @contract Only compatible tags; no inference, download or fallback.
pub fn list_models(python: &Path) -> Result<Vec<String>, OllamaError> {
    let text = run_adapter(python, "--list-models", Vec::new())?;
    parse_inventory(&text)
}

fn parse_inventory(text: &str) -> Result<Vec<String>, OllamaError> {
    let body = text
        .strip_prefix(MODELS_HEADER)
        .ok_or(OllamaError::InvalidResponse)?;
    if body.is_empty() {
        return Ok(Vec::new());
    }
    let body = body
        .strip_suffix('\n')
        .ok_or(OllamaError::InvalidResponse)?;
    let mut models = Vec::new();
    for tag in body.split('\n') {
        if !valid_model(tag)
            || models.len() >= MAX_SUPPORTED_MODELS
            || models
                .last()
                .is_some_and(|last: &String| last.as_str() >= tag)
        {
            return Err(OllamaError::InvalidResponse);
        }
        models.push(tag.to_owned());
    }
    Ok(models)
}

fn run_adapter(python: &Path, operation: &str, frame: Vec<u8>) -> Result<String, OllamaError> {
    if !python.is_absolute() || !python.is_file() {
        return Err(OllamaError::InvalidConfiguration);
    }
    let mut command = Command::new(python);
    command
        .env_clear()
        .args(["-I", "-S", "-c", ADAPTER, operation])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    #[cfg(windows)]
    if let Some(root) = std::env::var_os("SystemRoot") {
        command.env("SystemRoot", root);
    }
    let mut child = command.spawn().map_err(|_| OllamaError::Spawn)?;
    let started = Instant::now();
    let result = (|| {
        let mut input = child.stdin.take().ok_or(OllamaError::Communication)?;
        let output = child.stdout.take().ok_or(OllamaError::Communication)?;
        let (sender, receiver) = mpsc::sync_channel(1);
        let worker = thread::Builder::new()
            .spawn(move || {
                let result = (|| {
                    input.write_all(&frame)?;
                    drop(input);
                    let mut bytes = Vec::new();
                    output
                        .take((MAX_RESPONSE_BYTES + 1) as u64)
                        .read_to_end(&mut bytes)?;
                    Ok::<_, std::io::Error>(bytes)
                })();
                let _ = sender.send(result);
            })
            .map_err(|_| OllamaError::Communication)?;
        let bytes = receiver
            .recv_timeout(TIMEOUT.saturating_sub(started.elapsed()))
            .map_err(|error| match error {
                mpsc::RecvTimeoutError::Timeout => OllamaError::Deadline,
                mpsc::RecvTimeoutError::Disconnected => OllamaError::Communication,
            })?
            .map_err(|_| OllamaError::Communication)?;
        worker.join().map_err(|_| OllamaError::Communication)?;
        loop {
            if started.elapsed() >= TIMEOUT {
                return Err(OllamaError::Deadline);
            }
            if let Some(status) = child.try_wait().map_err(|_| OllamaError::Communication)? {
                if !status.success() {
                    return Err(OllamaError::Provider);
                }
                return response_text(bytes);
            }
            thread::sleep(POLL_INTERVAL);
        }
    })();
    if result.is_err() {
        cleanup(&mut child)?;
    }
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn explicit_model_tag_rejects_cloud_and_path_like_values() {
        assert!(valid_model("qwen2.5:3b"));
        for model in [
            "",
            "qwen2.5",
            "a:cloud",
            "https://a:b",
            "a:b:c",
            "../a:b",
            "a:",
        ] {
            assert!(!valid_model(model));
        }
    }

    #[test]
    fn provider_text_rejects_invalid_utf8_controls_and_oversize() {
        assert_eq!(
            response_text("Merhaba Türkiye\n".as_bytes().to_vec()).unwrap(),
            "Merhaba Türkiye\n"
        );
        for bytes in [
            vec![0xff],
            vec![0x1b],
            vec![],
            vec![b'a'; MAX_RESPONSE_BYTES + 1],
        ] {
            assert_eq!(response_text(bytes), Err(OllamaError::InvalidResponse));
        }
    }

    #[test]
    fn inventory_requires_exact_sorted_supported_tags() {
        assert!(parse_inventory(MODELS_HEADER).unwrap().is_empty());
        let valid = format!("{MODELS_HEADER}a:1\nb:2\n");
        assert_eq!(parse_inventory(&valid).unwrap(), ["a:1", "b:2"]);
        for invalid in ["a:1", "b:2\na:1\n", "a:1\na:1\n", "a:cloud\n", "\n"] {
            assert_eq!(
                parse_inventory(&format!("{MODELS_HEADER}{invalid}")),
                Err(OllamaError::InvalidResponse)
            );
        }
    }

    #[test]
    fn relative_interpreter_is_rejected_before_spawn() {
        assert_eq!(
            chat(Path::new("python"), "qwen2.5:3b", b"Merhaba".to_vec()),
            Err(OllamaError::InvalidConfiguration)
        );
    }
}
