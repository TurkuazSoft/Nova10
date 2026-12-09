// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/chat/framed.rs
// Amac: GUI icin sinirli, tipli sohbet stream sozlesmesi
// Modul - Rust
// Version: 0.1.0
// Aciklama: NOVA10-UI/1; exact UTF-8 response frames and explicit controls
// Bagimli Oldugu Katman: CLI | Presentation

use super::{reply, ChatError, Provider, Session, MAX_PROMPT_BYTES};
use std::io::{Read, Write};

const HEADER: &[u8] = b"NOVA10-UI/1\n";
const MAX_INPUT: usize = MAX_PROMPT_BYTES + 1;
const MAX_OUTPUT: usize = 16_385;
const PROMPT: u8 = 1;
const RESET: u8 = 2;
const EXIT: u8 = 3;
const ERROR: u8 = 4;
const READY: u8 = 5;

enum Request {
    Prompt(String),
    Reset,
    Exit,
}

// @dev-id NOVA10-CLI-010
// @purpose Uzunlugu allocation oncesi denetle, mesaj ve kontrolu ayir.
// @contract No resynchronization after malformed frame; clean EOF only.
fn read_request(reader: &mut impl Read) -> Result<Option<Request>, ChatError> {
    let mut length = [0; 4];
    match reader.read(&mut length[..1]) {
        Ok(0) => return Ok(None),
        Ok(_) => {}
        Err(_) => return Err(ChatError::Input),
    }
    reader
        .read_exact(&mut length[1..])
        .map_err(|_| ChatError::Input)?;
    let size = u32::from_be_bytes(length) as usize;
    if !(1..=MAX_INPUT).contains(&size) {
        return Err(ChatError::Oversized);
    }
    let mut body = vec![0; size];
    reader
        .read_exact(&mut body)
        .map_err(|_| ChatError::Input)?;
    match body[0] {
        PROMPT if size > 1 => {
            let prompt =
                String::from_utf8(body[1..].to_vec()).map_err(|_| ChatError::InvalidText)?;
            if prompt.trim().is_empty() || prompt.chars().any(char::is_control) {
                return Err(ChatError::InvalidText);
            }
            Ok(Some(Request::Prompt(prompt)))
        }
        RESET if size == 1 => Ok(Some(Request::Reset)),
        EXIT if size == 1 => Ok(Some(Request::Exit)),
        _ => Err(ChatError::InvalidText),
    }
}

fn send(writer: &mut impl Write, kind: u8, text: &str) -> Result<(), ChatError> {
    let size = text.len() + 1;
    if size > MAX_OUTPUT {
        return Err(ChatError::Oversized);
    }
    writer
        .write_all(&(size as u32).to_be_bytes())
        .and_then(|()| writer.write_all(&[kind]))
        .and_then(|()| writer.write_all(text.as_bytes()))
        .and_then(|()| writer.flush())
        .map_err(|_| ChatError::Output)
}

// @dev-id NOVA10-CLI-011
// @purpose Mevcut sohbet servisini GUI'ye tipli olaylarla sunar.
// @contract Session ready is not server readiness; context errors recoverable.
// All other input/provider failures terminate; model text never becomes control.
pub fn run(
    provider: Provider,
    mut reader: impl Read,
    mut writer: impl Write,
) -> Result<(), ChatError> {
    writer.write_all(HEADER).map_err(|_| ChatError::Output)?;
    let mode = match &provider {
        Provider::Fixture => "fixture",
        Provider::Ollama { .. } => "ollama",
    };
    send(
        &mut writer,
        READY,
        &format!("{}\n{mode}", env!("CARGO_PKG_VERSION")),
    )?;
    let mut session = Session::default();
    loop {
        let request = match read_request(&mut reader) {
            Ok(request) => request,
            Err(error) => {
                send(&mut writer, ERROR, "INVALID_REQUEST")?;
                return Err(error);
            }
        };
        match request {
            None | Some(Request::Exit) => return send(&mut writer, EXIT, ""),
            Some(Request::Reset) => {
                session.reset();
                send(&mut writer, RESET, "")?;
            }
            Some(Request::Prompt(prompt)) => {
                let result = reply(&provider, &session, &prompt).and_then(|response| {
                    session.remember(prompt, response.clone())?;
                    Ok(response)
                });
                match result {
                    Ok(response) => send(&mut writer, PROMPT, &response)?,
                    Err(ChatError::ContextLimit) => {
                        send(&mut writer, ERROR, "CONTEXT_LIMIT")?;
                    }
                    Err(error) => {
                        send(&mut writer, ERROR, "PROVIDER_FAILURE")?;
                        return Err(error);
                    }
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn output_preserves_multiline_utf8_as_one_frame() {
        let mut output = Vec::new();
        let text = "Birinci satır\n/exit\nİkinci satır";
        send(&mut output, PROMPT, text).unwrap();
        assert_eq!(&output[..4], &((text.len() + 1) as u32).to_be_bytes());
        assert_eq!(output[4], PROMPT);
        assert_eq!(&output[5..], text.as_bytes());
    }

    #[test]
    fn malformed_input_rejects_truncation_and_oversize() {
        for mut input in [
            &b"\0"[..],
            &b"\0\0\0\0"[..],
            &b"\0\0\x10\x02"[..],
            &b"\0\0\0\x02\x02x"[..],
            &b"\0\0\0\x02\x01\xff"[..],
        ] {
            assert!(read_request(&mut input).is_err());
        }
        assert!(read_request(&mut &b""[..]).unwrap().is_none());
    }
}
