// Dosya Yolu: REPO_ROOT/crates/nova10-ipc/src/envelope.rs
// Amac: Surumlu semantic IPC envelope
// Modul - Rust
// Version: 0.1.0
// Aciklama: Tipli mesaj basligi ve sinirli UTF-8 payload
// Bagimli Oldugu Katman: Core

use crate::{decode_frame, encode_frame, FrameError};
use nova10_core::{RequestId, PROTOCOL_VERSION};
use std::{error::Error, fmt};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MessageKind {
    Hello,
    Heartbeat,
    Request,
    Result,
    Error,
}

impl MessageKind {
    fn wire(self) -> &'static str {
        match self {
            Self::Hello => "HELLO",
            Self::Heartbeat => "HEARTBEAT",
            Self::Request => "REQUEST",
            Self::Result => "RESULT",
            Self::Error => "ERROR",
        }
    }

    fn parse(value: &str) -> Result<Self, EnvelopeError> {
        match value {
            "HELLO" => Ok(Self::Hello),
            "HEARTBEAT" => Ok(Self::Heartbeat),
            "REQUEST" => Ok(Self::Request),
            "RESULT" => Ok(Self::Result),
            "ERROR" => Ok(Self::Error),
            _ => Err(EnvelopeError::UnknownKind),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum EnvelopeError {
    Frame(FrameError),
    MissingFields,
    UnsupportedVersion,
    InvalidRequestId,
    UnknownKind,
    UnexpectedPayload,
}

impl fmt::Display for EnvelopeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Frame(error) => write!(f, "{error}"),
            Self::MissingFields => f.write_str("missing envelope fields"),
            Self::UnsupportedVersion => f.write_str("unsupported protocol version"),
            Self::InvalidRequestId => f.write_str("invalid request identifier"),
            Self::UnknownKind => f.write_str("unknown message kind"),
            Self::UnexpectedPayload => f.write_str("unexpected message payload"),
        }
    }
}

impl Error for EnvelopeError {}

impl From<FrameError> for EnvelopeError {
    fn from(value: FrameError) -> Self {
        Self::Frame(value)
    }
}

#[derive(Clone, PartialEq, Eq)]
pub struct Envelope<'a> {
    pub kind: MessageKind,
    pub request_id: RequestId,
    pub payload: &'a str,
}

impl fmt::Debug for Envelope<'_> {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Envelope")
            .field("kind", &self.kind)
            .field("payload_bytes", &self.payload.len())
            .finish_non_exhaustive()
    }
}

impl Envelope<'_> {
    fn validate(&self) -> Result<(), EnvelopeError> {
        if matches!(self.kind, MessageKind::Hello | MessageKind::Heartbeat)
            && !self.payload.is_empty()
        {
            return Err(EnvelopeError::UnexpectedPayload);
        }
        Ok(())
    }

    pub fn encode(&self) -> Result<Vec<u8>, EnvelopeError> {
        self.validate()?;
        // Validate before allocating a formatted body.
        if self.payload.len() > nova10_core::MAX_FRAME_BYTES {
            return Err(FrameError::OversizedBody.into());
        }
        let body = format!(
            "{}\n{}\n{}\n{}",
            PROTOCOL_VERSION,
            self.kind.wire(),
            self.request_id.as_str(),
            self.payload
        );
        Ok(encode_frame(&body)?)
    }
}

// @dev-id NOVA10-IPC-002
// @purpose Surum ve mesaj basligini fail-closed dogrular.
// @reason Bilinmeyen protokol ve mesaj turleri dispatch edilmemelidir.
// @contract Payload opaque data; authentication and authorization are absent.
pub fn decode_envelope(frame: &[u8]) -> Result<Envelope<'_>, EnvelopeError> {
    let mut fields = decode_frame(frame)?.splitn(4, '\n');
    let version = fields.next().ok_or(EnvelopeError::MissingFields)?;
    let kind = fields.next().ok_or(EnvelopeError::MissingFields)?;
    let request_id = fields.next().ok_or(EnvelopeError::MissingFields)?;
    let payload = fields.next().ok_or(EnvelopeError::MissingFields)?;
    if version != PROTOCOL_VERSION.to_string() {
        return Err(EnvelopeError::UnsupportedVersion);
    }
    let envelope = Envelope {
        kind: MessageKind::parse(kind)?,
        request_id: RequestId::parse(request_id).map_err(|_| EnvelopeError::InvalidRequestId)?,
        payload,
    };
    envelope.validate()?;
    Ok(envelope)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn round_trip_opaque_payload() {
        let envelope = Envelope {
            kind: MessageKind::Request,
            request_id: RequestId::parse("req-1").unwrap(),
            payload: "first\nTürkçe",
        };
        let frame = envelope.encode().unwrap();
        assert_eq!(decode_envelope(&frame), Ok(envelope));
    }

    #[test]
    fn rejects_invalid_header_fields() {
        for (body, error) in [
            ("2\nHELLO\nid\n", EnvelopeError::UnsupportedVersion),
            ("01\nHELLO\nid\n", EnvelopeError::UnsupportedVersion),
            ("1\nUNKNOWN\nid\n", EnvelopeError::UnknownKind),
            ("1\nHELLO\n../x\n", EnvelopeError::InvalidRequestId),
            ("1\nHELLO\nid", EnvelopeError::MissingFields),
            ("1\nHELLO\nid\nclaim", EnvelopeError::UnexpectedPayload),
        ] {
            let frame = encode_frame(body).unwrap();
            assert_eq!(decode_envelope(&frame), Err(error));
        }
    }

    #[test]
    fn rejects_control_payload_on_encode() {
        let envelope = Envelope {
            kind: MessageKind::Heartbeat,
            request_id: RequestId::parse("id").unwrap(),
            payload: "not allowed",
        };
        assert_eq!(envelope.encode(), Err(EnvelopeError::UnexpectedPayload));
    }

    #[test]
    fn debug_redacts_payload_and_identifier() {
        let envelope = Envelope {
            kind: MessageKind::Result,
            request_id: RequestId::parse("private-id").unwrap(),
            payload: "private-payload",
        };
        let output = format!("{envelope:?}");
        assert!(!output.contains("private-id"));
        assert!(!output.contains("private-payload"));
    }
}
