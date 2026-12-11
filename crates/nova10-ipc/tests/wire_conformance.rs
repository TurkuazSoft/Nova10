// Dosya Yolu: REPO_ROOT/crates/nova10-ipc/tests/wire_conformance.rs
// Amac: Public IPC sozlesmesini byte duzeyinde sabitlemek
// Modul - Rust integration test
// Version: 0.1.0
// Aciklama: Sentetik fixture; tasima, kimlik veya dispatch yok
// Bagimli Oldugu Katman: IPC

use nova10_core::{RequestId, MAX_FRAME_BYTES};
use nova10_ipc::{
    envelope::{decode_envelope, Envelope, EnvelopeError, MessageKind},
    session::{Observation, SessionError, WorkerObservation},
    FrameError,
};

const HELLO: &[u8] = b"\0\0\0\x0c1\nHELLO\nobs\n";
const HEARTBEAT: &[u8] = b"\0\0\0\x0f1\nHEARTBEAT\nhb\n";
const RESULT: &[u8] = b"\0\0\0\x171\nRESULT\nid\nT\xc3\xbcrk\xc3\xa7e\nOK";

#[test]
fn version_one_wire_vectors_are_stable() {
    for (frame, kind, id, payload) in [
        (HELLO, MessageKind::Hello, "obs", ""),
        (HEARTBEAT, MessageKind::Heartbeat, "hb", ""),
        (RESULT, MessageKind::Result, "id", "Türkçe\nOK"),
    ] {
        let expected = Envelope {
            kind,
            request_id: RequestId::parse(id).unwrap(),
            payload,
        };
        assert_eq!(decode_envelope(frame), Ok(expected.clone()));
        assert_eq!(expected.encode().unwrap(), frame);
    }
}

#[test]
fn complete_envelope_header_counts_toward_wire_limit() {
    // "1\nRESULT\nid\n" consumes 12 body bytes.
    let payload = "x".repeat(MAX_FRAME_BYTES - 12);
    let envelope = Envelope {
        kind: MessageKind::Result,
        request_id: RequestId::parse("id").unwrap(),
        payload: &payload,
    };
    let frame = envelope.encode().unwrap();
    assert_eq!(frame.len(), 4 + MAX_FRAME_BYTES);
    assert_eq!(decode_envelope(&frame), Ok(envelope.clone()));
    let payload_too_long = format!("{payload}x");
    assert_eq!(
        Envelope {
            payload: &payload_too_long,
            ..envelope
        }
        .encode(),
        Err(EnvelopeError::Frame(FrameError::OversizedBody))
    );
}

#[test]
fn rejected_frame_does_not_reserve_observation_identifier() {
    let mut observation = WorkerObservation::default();
    let forbidden = Envelope {
        kind: MessageKind::Result,
        request_id: RequestId::parse("hb").unwrap(),
        payload: "synthetic",
    }
    .encode()
    .unwrap();
    assert_eq!(
        observation.observe(HEARTBEAT),
        Err(SessionError::HelloRequired)
    );
    assert_eq!(observation.observe(HELLO), Ok(Observation::HelloObserved));
    assert_eq!(
        observation.observe(&forbidden),
        Err(SessionError::ExecutionForbidden)
    );
    assert_eq!(
        observation.observe(HEARTBEAT),
        Ok(Observation::HeartbeatObserved)
    );
    assert_eq!(
        observation.observe(HEARTBEAT),
        Err(SessionError::ReplayedRequest)
    );
    // This observer is not identity or cross-session replay protection.
    let mut separate = WorkerObservation::default();
    assert_eq!(separate.observe(HELLO), Ok(Observation::HelloObserved));
}

#[test]
fn envelope_rejects_incomplete_and_concatenated_frames() {
    for offset in 0..RESULT.len() {
        assert!(decode_envelope(&RESULT[..offset]).is_err());
    }
    let combined = [HELLO, HEARTBEAT].concat();
    assert_eq!(
        decode_envelope(&combined),
        Err(EnvelopeError::Frame(FrameError::LengthMismatch))
    );
}
