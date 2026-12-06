// Dosya Yolu: REPO_ROOT/crates/nova10-ipc/src/lib.rs
// Amac: Sinirli IPC frame codec
// Modul - Rust
// Version: 0.1.0
// Aciklama: Bellekte tam frame kodlama ve dogrulama
// Bagimli Oldugu Katman: Core

use nova10_core::MAX_FRAME_BYTES;
use std::{error::Error, fmt, str};

#[cfg(feature = "experimental-auth")]
pub mod auth_proof;
pub mod auth_transcript;
#[cfg(feature = "experimental-auth")]
pub mod auth_wire;
pub mod challenge;
pub mod envelope;
#[cfg(feature = "experimental-auth")]
pub mod message_integrity;
pub mod session;
pub mod stream;

const HEADER_BYTES: usize = 4;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FrameError {
    MissingHeader,
    EmptyBody,
    OversizedBody,
    LengthMismatch,
    InvalidUtf8,
}

impl fmt::Display for FrameError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::MissingHeader => "missing frame header",
            Self::EmptyBody => "empty frame body",
            Self::OversizedBody => "oversized frame body",
            Self::LengthMismatch => "frame length mismatch",
            Self::InvalidUtf8 => "invalid frame encoding",
        })
    }
}

impl Error for FrameError {}

fn validate_length(length: usize) -> Result<(), FrameError> {
    if length == 0 {
        return Err(FrameError::EmptyBody);
    }
    if length > MAX_FRAME_BYTES {
        return Err(FrameError::OversizedBody);
    }
    Ok(())
}

pub fn encode_frame(body: &str) -> Result<Vec<u8>, FrameError> {
    validate_length(body.len())?;
    let mut frame = Vec::with_capacity(HEADER_BYTES + body.len());
    frame.extend_from_slice(&(body.len() as u32).to_be_bytes());
    frame.extend_from_slice(body.as_bytes());
    Ok(frame)
}

// @dev-id NOVA10-IPC-001
// @purpose Tam bir frame'in boyutunu ve UTF-8 icerigini dogrular.
// @reason Guvenilmeyen uzunluklarla allocation veya sinir asimini onler.
// @contract Basarili parse kimlik, yetki veya semantic envelope kaniti degildir.
pub fn decode_frame(frame: &[u8]) -> Result<&str, FrameError> {
    let header: [u8; HEADER_BYTES] = frame
        .get(..HEADER_BYTES)
        .ok_or(FrameError::MissingHeader)?
        .try_into()
        .map_err(|_| FrameError::MissingHeader)?;
    let length = u32::from_be_bytes(header) as usize;
    validate_length(length)?;
    let body = &frame[HEADER_BYTES..];
    if body.len() != length {
        return Err(FrameError::LengthMismatch);
    }
    str::from_utf8(body).map_err(|_| FrameError::InvalidUtf8)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn round_trip_unicode_and_header() {
        let frame = encode_frame("Türkçe").unwrap();
        assert_eq!(&frame[..4], &8_u32.to_be_bytes());
        assert_eq!(decode_frame(&frame), Ok("Türkçe"));
    }

    #[test]
    fn maximum_body_round_trip() {
        let body = "x".repeat(MAX_FRAME_BYTES);
        let frame = encode_frame(&body).unwrap();
        assert_eq!(decode_frame(&frame), Ok(body.as_str()));
    }

    #[test]
    fn rejects_empty_and_oversized() {
        assert_eq!(encode_frame(""), Err(FrameError::EmptyBody));
        assert_eq!(
            encode_frame(&"x".repeat(MAX_FRAME_BYTES + 1)),
            Err(FrameError::OversizedBody)
        );
        assert_eq!(decode_frame(&[0; 4]), Err(FrameError::EmptyBody));
        assert_eq!(
            decode_frame(&u32::MAX.to_be_bytes()),
            Err(FrameError::OversizedBody)
        );
    }

    #[test]
    fn rejects_missing_truncated_and_trailing_data() {
        assert_eq!(decode_frame(&[0; 3]), Err(FrameError::MissingHeader));
        assert_eq!(
            decode_frame(&[0, 0, 0, 2, b'a']),
            Err(FrameError::LengthMismatch)
        );
        assert_eq!(
            decode_frame(&[0, 0, 0, 1, b'a', b'b']),
            Err(FrameError::LengthMismatch)
        );
    }

    #[test]
    fn rejects_invalid_utf8() {
        assert_eq!(
            decode_frame(&[0, 0, 0, 1, 0xff]),
            Err(FrameError::InvalidUtf8)
        );
    }

    #[test]
    fn rejects_every_incomplete_prefix() {
        let frame = encode_frame("hello").unwrap();
        for length in 0..frame.len() {
            assert!(decode_frame(&frame[..length]).is_err());
        }
    }
}
