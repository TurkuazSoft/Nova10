// Dosya Yolu: REPO_ROOT/crates/nova10-ipc/src/auth_wire.rs
// Amac: Deneysel worker proof wire kontrati
// Modul - Rust
// Version: 0.1.0
// Aciklama: Kanonik session ve MAC alanlari; dispatch yetkisi vermez
// Bagimli Oldugu Katman: IPC | Core

//! Experimental proof and observation frames. Parsing does not authorize tasks.

use crate::{auth_transcript::AUTH_FIELD_BYTES, decode_frame, encode_frame, FrameError};
use nova10_core::PROTOCOL_VERSION;

type Field = [u8; AUTH_FIELD_BYTES];
const KIND: &str = "WORKER_PROOF";
const OBSERVATION_KIND: &str = "WORKER_HEARTBEAT";
const HEX_BYTES: usize = AUTH_FIELD_BYTES * 2;
const ALPHABET: &[u8; 16] = b"0123456789abcdef";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ProofWireError {
    Frame(FrameError),
    MissingFields,
    Version,
    Kind,
    InvalidSession,
    InvalidTag,
}

fn hex(field: &Field) -> String {
    let mut output = String::with_capacity(HEX_BYTES);
    for &byte in field {
        output.push(char::from(ALPHABET[usize::from(byte >> 4)]));
        output.push(char::from(ALPHABET[usize::from(byte & 15)]));
    }
    output
}

fn nibble(byte: u8) -> Option<u8> {
    match byte {
        b'0'..=b'9' => Some(byte - b'0'),
        b'a'..=b'f' => Some(byte - b'a' + 10),
        _ => None,
    }
}

fn parse_hex(value: &str) -> Option<Field> {
    if value.len() != HEX_BYTES {
        return None;
    }
    let mut result = [0; AUTH_FIELD_BYTES];
    for (out, pair) in result.iter_mut().zip(value.as_bytes().chunks_exact(2)) {
        *out = (nibble(pair[0])? << 4) | nibble(pair[1])?;
    }
    Some(result)
}

pub fn encode_worker_proof(session: &Field, tag: &Field) -> Result<Vec<u8>, ProofWireError> {
    let body = format!(
        "{}\n{}\n{}\n{}",
        PROTOCOL_VERSION,
        KIND,
        hex(session),
        hex(tag)
    );
    encode_frame(&body).map_err(ProofWireError::Frame)
}

// @dev-id NOVA10-IPC-012
// @purpose Proof frame surum, tur, session ve MAC uzunlugunu dogrular.
// @reason Bozuk veya farkli oturum mesajlari MAC dogrulamasina gecmemeli.
// @contract Strict lowercase hex; parse result is not authentication.
pub fn decode_worker_proof(frame: &[u8]) -> Result<(Field, Field), ProofWireError> {
    let body = decode_frame(frame).map_err(ProofWireError::Frame)?;
    let mut fields = body.splitn(4, '\n');
    let version = fields.next().ok_or(ProofWireError::MissingFields)?;
    let kind = fields.next().ok_or(ProofWireError::MissingFields)?;
    let session = fields.next().ok_or(ProofWireError::MissingFields)?;
    let tag = fields.next().ok_or(ProofWireError::MissingFields)?;
    if version != PROTOCOL_VERSION.to_string() {
        return Err(ProofWireError::Version);
    }
    if kind != KIND {
        return Err(ProofWireError::Kind);
    }
    Ok((
        parse_hex(session).ok_or(ProofWireError::InvalidSession)?,
        parse_hex(tag).ok_or(ProofWireError::InvalidTag)?,
    ))
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ObservationWireError {
    Frame(FrameError),
    MissingFields,
    Version,
    Kind,
    InvalidSequence,
    InvalidTag,
}

pub struct ObservationFrame {
    pub sequence: u64,
    pub frame: Vec<u8>,
    pub tag: Field,
}

// @dev-id NOVA10-IPC-016
// @purpose Proof sonrasi heartbeat record icin kanonik wire parser.
// @reason Belirsiz sira numarasi, MAC encoding ve frame sinirlari reddedilmeli.
// @contract MAC covers reconstructed exact semantic frame; no authority.
pub fn decode_observation_frame(frame: &[u8]) -> Result<ObservationFrame, ObservationWireError> {
    let body = decode_frame(frame).map_err(ObservationWireError::Frame)?;
    let mut fields = body.splitn(5, '\n');
    let version = fields.next().ok_or(ObservationWireError::MissingFields)?;
    let kind = fields.next().ok_or(ObservationWireError::MissingFields)?;
    let sequence = fields.next().ok_or(ObservationWireError::MissingFields)?;
    let tag = fields.next().ok_or(ObservationWireError::MissingFields)?;
    let inner = fields.next().ok_or(ObservationWireError::MissingFields)?;
    if version != PROTOCOL_VERSION.to_string() {
        return Err(ObservationWireError::Version);
    }
    if kind != OBSERVATION_KIND {
        return Err(ObservationWireError::Kind);
    }
    let number: u64 = sequence
        .parse()
        .map_err(|_| ObservationWireError::InvalidSequence)?;
    if number == 0 || sequence != number.to_string() {
        return Err(ObservationWireError::InvalidSequence);
    }
    Ok(ObservationFrame {
        sequence: number,
        frame: encode_frame(inner).map_err(ObservationWireError::Frame)?,
        tag: parse_hex(tag).ok_or(ObservationWireError::InvalidTag)?,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn observation_frame_preserves_semantic_bytes() {
        let inner = "1\nHEARTBEAT\nhb-1\n";
        let body = format!("1\nWORKER_HEARTBEAT\n1\n{}\n{inner}", "ab".repeat(32));
        let record = decode_observation_frame(&encode_frame(&body).unwrap()).unwrap();
        assert_eq!(record.sequence, 1);
        assert_eq!(record.tag, [0xab; 32]);
        assert_eq!(record.frame, encode_frame(inner).unwrap());
    }

    #[test]
    fn observation_frame_rejects_noncanonical_sequence_and_tag() {
        let tag = "ab".repeat(32);
        for sequence in ["0", "01", "+1", "-1", "18446744073709551616", "1 "] {
            let body = format!("1\nWORKER_HEARTBEAT\n{sequence}\n{tag}\n1\nHEARTBEAT\nid\n");
            assert!(matches!(
                decode_observation_frame(&encode_frame(&body).unwrap()),
                Err(ObservationWireError::InvalidSequence)
            ));
        }
        let body = format!(
            "1\nWORKER_HEARTBEAT\n1\n{}\n1\nHEARTBEAT\nid\n",
            tag.to_uppercase()
        );
        assert!(matches!(
            decode_observation_frame(&encode_frame(&body).unwrap()),
            Err(ObservationWireError::InvalidTag)
        ));
    }

    #[test]
    fn exact_canonical_frame() {
        let session = [0xab; 32];
        let tag = [0xcd; 32];
        let frame = encode_worker_proof(&session, &tag).unwrap();
        let expected = format!("1\nWORKER_PROOF\n{}\n{}", "ab".repeat(32), "cd".repeat(32));
        assert_eq!(decode_frame(&frame).unwrap(), expected);
        assert_eq!(decode_worker_proof(&frame), Ok((session, tag)));
    }

    #[test]
    fn rejects_noncanonical_fields_and_other_message_kinds() {
        let session = "ab".repeat(32);
        let tag = "cd".repeat(32);
        for (body, expected) in [
            (
                format!("2\nWORKER_PROOF\n{session}\n{tag}"),
                ProofWireError::Version,
            ),
            (
                format!("1\nREQUEST\n{session}\n{tag}"),
                ProofWireError::Kind,
            ),
            (
                format!("1\nWORKER_PROOF\n{}\n{tag}", session.to_uppercase()),
                ProofWireError::InvalidSession,
            ),
            (
                format!("1\nWORKER_PROOF\n{session}\n{}", &tag[..62]),
                ProofWireError::InvalidTag,
            ),
            (
                format!("1\nWORKER_PROOF\n{session}\n{tag}\n"),
                ProofWireError::InvalidTag,
            ),
        ] {
            let frame = encode_frame(&body).unwrap();
            assert_eq!(decode_worker_proof(&frame), Err(expected));
        }
    }
}
