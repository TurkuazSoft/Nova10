// Dosya Yolu: REPO_ROOT/crates/nova10-ipc/src/session.rs
// Amac: Yetkisiz worker oturum gozlemi
// Modul - Rust
// Version: 0.1.0
// Aciklama: HELLO sirasi ve sinirli tekrar kontrolu
// Bagimli Oldugu Katman: IPC

use crate::envelope::{decode_envelope, EnvelopeError, MessageKind};
use nova10_core::RequestId;
use std::collections::HashSet;

pub const MAX_OBSERVED_MESSAGES: usize = 1024;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Observation {
    HelloObserved,
    HeartbeatObserved,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SessionError {
    InvalidEnvelope(EnvelopeError),
    HelloRequired,
    DuplicateHello,
    ReplayedRequest,
    ExecutionForbidden,
    MessageLimitReached,
}

#[derive(Default)]
pub struct WorkerObservation {
    hello_seen: bool,
    seen: HashSet<RequestId>,
}

impl WorkerObservation {
    /// Called only by the proof-derived integrity verifier. No synthetic HELLO ID.
    #[cfg(feature = "experimental-auth")]
    pub(crate) fn after_verified_proof() -> Self {
        Self {
            hello_seen: true,
            seen: HashSet::new(),
        }
    }

    // @dev-id NOVA10-IPC-003
    // @purpose Kimlik dogrulanmadan sadece HELLO ve heartbeat gozlemler.
    // @reason Mesaj sirasi ve replay kontrolu execution authority vermez.
    // @contract No dispatch; bounded history without eviction.
    pub fn observe(&mut self, frame: &[u8]) -> Result<Observation, SessionError> {
        let envelope = decode_envelope(frame).map_err(SessionError::InvalidEnvelope)?;
        if !matches!(envelope.kind, MessageKind::Hello | MessageKind::Heartbeat) {
            return Err(SessionError::ExecutionForbidden);
        }
        if self.seen.contains(&envelope.request_id) {
            return Err(SessionError::ReplayedRequest);
        }
        if self.seen.len() >= MAX_OBSERVED_MESSAGES {
            return Err(SessionError::MessageLimitReached);
        }
        let observation = match (self.hello_seen, envelope.kind) {
            (false, MessageKind::Hello) => Observation::HelloObserved,
            (false, _) => return Err(SessionError::HelloRequired),
            (true, MessageKind::Heartbeat) => Observation::HeartbeatObserved,
            (true, _) => return Err(SessionError::DuplicateHello),
        };
        self.seen.insert(envelope.request_id);
        self.hello_seen = true;
        Ok(observation)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::envelope::Envelope;

    fn frame(kind: MessageKind, id: &str) -> Vec<u8> {
        Envelope {
            kind,
            request_id: RequestId::parse(id).unwrap(),
            payload: "",
        }
        .encode()
        .unwrap()
    }

    #[test]
    fn hello_precedes_heartbeat() {
        let mut session = WorkerObservation::default();
        let heartbeat = frame(MessageKind::Heartbeat, "hb");
        assert_eq!(
            session.observe(&heartbeat),
            Err(SessionError::HelloRequired)
        );
        assert_eq!(
            session.observe(&frame(MessageKind::Hello, "hello")),
            Ok(Observation::HelloObserved)
        );
        assert_eq!(
            session.observe(&heartbeat),
            Ok(Observation::HeartbeatObserved)
        );
        assert_eq!(
            session.observe(&heartbeat),
            Err(SessionError::ReplayedRequest)
        );
        assert_eq!(
            session.observe(&frame(MessageKind::Hello, "again")),
            Err(SessionError::DuplicateHello)
        );
    }

    #[test]
    fn observation_never_grants_execution() {
        let mut session = WorkerObservation::default();
        session
            .observe(&frame(MessageKind::Hello, "hello"))
            .unwrap();
        for kind in [
            MessageKind::Request,
            MessageKind::Result,
            MessageKind::Error,
        ] {
            assert_eq!(
                session.observe(&frame(kind, "req")),
                Err(SessionError::ExecutionForbidden)
            );
        }
    }

    #[test]
    fn history_is_bounded_without_eviction() {
        let mut session = WorkerObservation::default();
        session
            .observe(&frame(MessageKind::Hello, "hello"))
            .unwrap();
        for index in 1..MAX_OBSERVED_MESSAGES {
            session
                .observe(&frame(MessageKind::Heartbeat, &index.to_string()))
                .unwrap();
        }
        assert_eq!(
            session.observe(&frame(MessageKind::Heartbeat, "overflow")),
            Err(SessionError::MessageLimitReached)
        );
        assert_eq!(
            session.observe(&frame(MessageKind::Hello, "hello")),
            Err(SessionError::ReplayedRequest)
        );
    }

    #[test]
    fn malformed_message_does_not_advance_state() {
        let mut session = WorkerObservation::default();
        assert!(matches!(
            session.observe(&[0]),
            Err(SessionError::InvalidEnvelope(_))
        ));
        assert_eq!(
            session.observe(&frame(MessageKind::Heartbeat, "hb")),
            Err(SessionError::HelloRequired)
        );
    }
}
