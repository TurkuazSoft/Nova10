// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/chat.rs
// Amac: Sinirli sohbet ve explicit model saglayici secimi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Prompt boundary, fixture and Ollama provider
// Bagimli Oldugu Katman: CLI | Intelligence

use std::{io::BufRead, path::PathBuf};

mod ollama;

const MAX_PROMPT_BYTES: usize = 4096;

#[derive(Debug, PartialEq, Eq)]
pub enum ChatError {
    Input,
    Oversized,
    InvalidText,
    Ollama(ollama::OllamaError),
}

pub enum Provider {
    Fixture,
    Ollama { python: PathBuf, model: String },
}

// @dev-id NOVA10-CLI-001
// @purpose Tek UTF8 prompt icin allocation ve uzunluk siniri uygular.
// @contract Single line only; no shell, tool or file dispatch.
fn read_prompt(reader: impl BufRead) -> Result<String, ChatError> {
    let mut bytes = Vec::new();
    reader
        .take((MAX_PROMPT_BYTES + 2) as u64)
        .read_until(b'\n', &mut bytes)
        .map_err(|_| ChatError::Input)?;
    if bytes.last() == Some(&b'\n') {
        bytes.pop();
        if bytes.last() == Some(&b'\r') {
            bytes.pop();
        }
    }
    if bytes.len() > MAX_PROMPT_BYTES {
        return Err(ChatError::Oversized);
    }
    let prompt = String::from_utf8(bytes).map_err(|_| ChatError::InvalidText)?;
    if prompt.trim().is_empty() || prompt.chars().any(char::is_control) {
        return Err(ChatError::InvalidText);
    }
    Ok(prompt)
}

// @dev-id NOVA10-CLI-003
// @purpose User-selected provider ile bounded text response alir.
// @contract No fallback, tool execution or persistent conversation.
pub fn respond(provider: Provider, reader: impl BufRead) -> Result<String, ChatError> {
    let prompt = read_prompt(reader)?;
    match provider {
        Provider::Fixture => Ok(format!(
            "[FIXTURE - AI MODELİ DEĞİL] Girdi alındı: {} UTF-8 bayt.",
            prompt.len()
        )),
        Provider::Ollama { python, model } => {
            ollama::chat(&python, &model, prompt).map_err(ChatError::Ollama)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fixture_chat(reader: impl BufRead) -> Result<String, ChatError> {
        respond(Provider::Fixture, reader)
    }

    #[test]
    fn fixture_labels_output_and_accepts_turkish_utf8() {
        let result = fixture_chat("Merhaba Türkiye\r\n".as_bytes()).unwrap();
        assert!(result.starts_with("[FIXTURE - AI MODELİ DEĞİL]"));
        assert!(result.contains("16 UTF-8"));
    }

    #[test]
    fn fixture_rejects_invalid_empty_and_control_input() {
        for input in [&b""[..], &b" \n"[..], &b"\xff\n"[..], &b"\x1b[31m\n"[..]] {
            assert_eq!(fixture_chat(input), Err(ChatError::InvalidText));
        }
    }

    #[test]
    fn fixture_enforces_byte_limit_with_crlf() {
        let mut accepted = vec![b'a'; MAX_PROMPT_BYTES];
        accepted.extend_from_slice(b"\r\n");
        assert!(fixture_chat(accepted.as_slice()).is_ok());
        let oversized = vec![b'a'; MAX_PROMPT_BYTES + 1];
        assert_eq!(
            fixture_chat(oversized.as_slice()),
            Err(ChatError::Oversized)
        );
    }
}
