// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/chat.rs
// Amac: Sinirli sohbet ve explicit model saglayici secimi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Prompt boundary, fixture and Ollama provider
// Bagimli Oldugu Katman: CLI | Intelligence

use std::{
    io::{BufRead, Write},
    path::PathBuf,
};

pub mod framed;
mod ollama;
pub mod profile;
mod session;

use session::Session;

const MAX_PROMPT_BYTES: usize = 4096;

#[derive(Debug, PartialEq, Eq)]
pub enum ChatError {
    Input,
    Oversized,
    InvalidText,
    EndOfInput,
    ContextLimit,
    Output,
    Ollama(ollama::OllamaError),
}

// @dev-id NOVA10-CLI-008
// @purpose Read-only compatible model inventory from explicitly selected provider.
pub fn list_models(python: &std::path::Path) -> Result<Vec<String>, ChatError> {
    ollama::list_models(python).map_err(ChatError::Ollama)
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
    if bytes.is_empty() {
        return Err(ChatError::EndOfInput);
    }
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
    reply(&provider, &Session::default(), &prompt)
}

fn reply(provider: &Provider, session: &Session, prompt: &str) -> Result<String, ChatError> {
    let frame = session.request(prompt)?;
    match provider {
        Provider::Fixture => Ok(format!(
            "[FIXTURE - AI MODELİ DEĞİL] Girdi alındı: {} UTF-8 bayt.",
            prompt.len()
        )),
        Provider::Ollama { python, model } => {
            ollama::chat(python, model, frame).map_err(ChatError::Ollama)
        }
    }
}

// @dev-id NOVA10-CLI-006
// @purpose Kullanici kontrollu, gecici ve sinirli cok turlu sohbet.
// @contract Only /exit and /reset are local controls; no command execution.
pub fn interactive(
    provider: Provider,
    mut reader: impl BufRead,
    mut writer: impl Write,
) -> Result<(), ChatError> {
    let mut session = Session::default();
    loop {
        let prompt = match read_prompt(&mut reader) {
            Ok(prompt) => prompt,
            Err(ChatError::EndOfInput) => return Ok(()),
            Err(error) => return Err(error),
        };
        match prompt.as_str() {
            "/exit" => return Ok(()),
            "/reset" => {
                session.reset();
                writeln!(writer, "Sohbet geçmişi temizlendi.").map_err(|_| ChatError::Output)?;
            }
            _ => {
                let result = reply(&provider, &session, &prompt).and_then(|response| {
                    session.remember(prompt, response.clone())?;
                    Ok(response)
                });
                match result {
                    Ok(response) => {
                        writeln!(writer, "{response}").map_err(|_| ChatError::Output)?;
                    }
                    Err(ChatError::ContextLimit) => {
                        writeln!(writer, "Sohbet sınırı doldu. /reset veya /exit yazın.")
                            .map_err(|_| ChatError::Output)?;
                    }
                    Err(error) => return Err(error),
                }
            }
        }
        writer.flush().map_err(|_| ChatError::Output)?;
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
        assert_eq!(fixture_chat(&b""[..]), Err(ChatError::EndOfInput));
        for input in [&b" \n"[..], &b"\xff\n"[..], &b"\x1b[31m\n"[..]] {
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

    #[test]
    fn interactive_reset_and_exit_are_local_controls() {
        let mut output = Vec::new();
        interactive(
            Provider::Fixture,
            &b"a\n/reset\nb\n/exit\nc\n"[..],
            &mut output,
        )
        .unwrap();
        let text = String::from_utf8(output).unwrap();
        assert_eq!(text.matches("[FIXTURE").count(), 2);
        assert!(text.contains("Sohbet geçmişi temizlendi."));
    }
}
