// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/main.rs
// Amac: Salt okunur kanonik CLI ve deneysel sohbet girisi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Explicit fixture provider, bounded single-turn stdin
// Bagimli Oldugu Katman: Core

use std::{
    env,
    io::{self, BufRead, Read},
    process::ExitCode,
};

const HELP: &str =
    "NOVA10\nUsage: nova10 [--help | --version | chat --provider fixture]\n\
     Chat reads one UTF-8 line from stdin. Fixture is not an AI model.";
const MAX_PROMPT_BYTES: usize = 4096;

#[derive(Debug, PartialEq, Eq)]
enum ChatError {
    Input,
    Oversized,
    InvalidText,
}

// @dev-id NOVA10-CLI-001
// @purpose Tek UTF8 prompt icin allocation ve uzunluk siniri uygular.
// @contract Single line only; no shell, tool, network or file dispatch.
fn fixture_chat(reader: impl BufRead) -> Result<String, ChatError> {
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
    let prompt = std::str::from_utf8(&bytes).map_err(|_| ChatError::InvalidText)?;
    if prompt.trim().is_empty() || prompt.chars().any(char::is_control) {
        return Err(ChatError::InvalidText);
    }
    Ok(format!(
        "[FIXTURE - AI MODELİ DEĞİL] Girdi alındı: {} UTF-8 bayt.",
        bytes.len()
    ))
}

fn main() -> ExitCode {
    let mut args = env::args_os().skip(1);
    let arg = args.next();
    match arg.as_deref().and_then(|s| s.to_str()) {
        Some("--version") if args.next().is_none() => {
            println!("NOVA10 {}", env!("CARGO_PKG_VERSION"));
            ExitCode::SUCCESS
        }
        Some("--help") if args.next().is_none() => {
            println!("{HELP}");
            ExitCode::SUCCESS
        }
        None if arg.is_none() => {
            println!("{HELP}");
            ExitCode::SUCCESS
        }
        Some("chat") => {
            let flag = args.next();
            let provider = args.next();
            if flag.as_deref().and_then(|s| s.to_str()) != Some("--provider")
                || provider.as_deref().and_then(|s| s.to_str()) != Some("fixture")
                || args.next().is_some()
            {
                eprintln!("{HELP}");
                return ExitCode::from(2);
            }
            eprintln!("Deneme modu: bir satır yazın. Gerçek model kullanılmıyor.");
            match fixture_chat(io::stdin().lock()) {
                Ok(response) => {
                    println!("{response}");
                    ExitCode::SUCCESS
                }
                Err(error) => {
                    eprintln!("Chat input rejected: {error:?}");
                    ExitCode::from(2)
                }
            }
        }
        _ => {
            eprintln!("{HELP}");
            ExitCode::from(2)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fixture_labels_output_and_accepts_turkish_utf8() {
        let result = fixture_chat("Merhaba Türkiye\r\n".as_bytes()).unwrap();
        assert!(result.starts_with("[FIXTURE - AI MODELİ DEĞİL]"));
        assert!(result.contains("15 UTF-8"));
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
