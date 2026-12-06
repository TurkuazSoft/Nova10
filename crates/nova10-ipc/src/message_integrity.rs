// Dosya Yolu: REPO_ROOT/crates/nova10-ipc/src/message_integrity.rs
// Amac: Deneysel proof sonrasi heartbeat MAC ve sira kontrolu
// Modul - Rust
// Version: 0.1.0
// Aciklama: Tek yonlu domain separation ve terminal hata politikasi
// Bagimli Oldugu Katman: IPC | Crypto

//! Diagnostic integrity only. No pipe binding, confidentiality, dispatch,
//! peer attestation, or automatic timers. The trusted host drives the clock.

use crate::{
    auth_proof::ProofError,
    auth_transcript::AUTH_FIELD_BYTES,
    envelope::EnvelopeError,
    session::{SessionError, WorkerObservation, MAX_OBSERVED_MESSAGES},
    HEADER_BYTES,
};
use hmac::{Hmac, Mac};
use nova10_core::{MAX_FRAME_BYTES, PROTOCOL_VERSION};
use sha2::Sha256;
use std::time::{Duration, Instant};
use zeroize::Zeroizing;

type Field = [u8; AUTH_FIELD_BYTES];
type HmacSha256 = Hmac<Sha256>;
const KEY_DOMAIN: &[u8] = b"NOVA10/WORKER-MESSAGE-KEY/1\0";
const MESSAGE_DOMAIN: &[u8] = b"NOVA10/WORKER-MESSAGE/1\0";
/// Experimental limits, not production configuration defaults.
pub const OBSERVATION_IDLE_TIMEOUT: Duration = Duration::from_secs(10);
pub const MAX_OBSERVATION_LIFETIME: Duration = Duration::from_secs(60);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum IntegrityError {
    Closed,
    SequenceMismatch,
    OversizedFrame,
    InvalidTag,
    Envelope(EnvelopeError),
    ForbiddenKind,
    Observation(SessionError),
    IdleTimeout,
    LifetimeExpired,
    ClockRegression,
}

/// Non-cloneable verifier for worker-to-host heartbeat integrity.
/// Only a verified one-use proof can construct it outside this module.
/// The host must drive tick during idle periods and enforce transport and identity.
#[must_use]
pub struct ObservationIntegrity {
    key: Option<Zeroizing<Vec<u8>>>,
    session: Field,
    next_sequence: u64,
    observation: WorkerObservation,
    started: Instant,
    last_progress: Instant,
    last_tick: Instant,
}

fn message_mac(key: &[u8], session: &Field, sequence: u64, frame: &[u8]) -> HmacSha256 {
    // HMAC accepts every key length; the stored derived key is 32 bytes.
    let mut mac = HmacSha256::new_from_slice(key).expect("HMAC accepts fixed key");
    mac.update(MESSAGE_DOMAIN);
    mac.update(&PROTOCOL_VERSION.to_be_bytes());
    mac.update(session);
    mac.update(&sequence.to_be_bytes());
    mac.update(frame);
    mac
}

impl ObservationIntegrity {
    // @dev-id NOVA10-IPC-013
    // @purpose Verified HELLO transcript'inden ayri worker mesaj anahtari turetir.
    // @reason Launch key ve proof MAC mesaj MAC'i olarak tekrar kullanilmamali.
    // @contract Fixed HMAC domain; public context; no peer admission.
    pub(crate) fn from_verified(
        key: &[u8],
        proof_input: &[u8],
        session: Field,
        now: Instant,
    ) -> Result<Self, ProofError> {
        let mut mac = HmacSha256::new_from_slice(key).map_err(|_| ProofError::InvalidKey)?;
        mac.update(KEY_DOMAIN);
        mac.update(proof_input);
        let derived = Zeroizing::new(mac.finalize().into_bytes().to_vec());
        Ok(Self {
            key: Some(derived),
            session,
            next_sequence: 1,
            observation: WorkerObservation::after_verified_proof(),
            started: now,
            last_progress: now,
            last_tick: now,
        })
    }

    // @dev-id NOVA10-IPC-014
    // @purpose Worker heartbeat MAC ve monoton sira numarasini denetler.
    // @reason Tekrar, bosluk, degistirilmis frame veya task mesaji kabul edilmemeli.
    // @contract Any rejection closes the verifier; success grants no authority.
    pub fn verify_heartbeat(
        &mut self,
        now: Instant,
        sequence: u64,
        frame: &[u8],
        tag: &[u8],
    ) -> Result<(), IntegrityError> {
        self.tick(now)?;
        let result = self.check(sequence, frame, tag);
        if result.is_err() || self.next_sequence == MAX_OBSERVED_MESSAGES as u64 {
            self.close();
        } else {
            self.next_sequence += 1;
            self.last_progress = now;
        }
        result
    }

    fn check(&mut self, sequence: u64, frame: &[u8], tag: &[u8]) -> Result<(), IntegrityError> {
        let key = self.key.as_ref().ok_or(IntegrityError::Closed)?;
        if sequence != self.next_sequence {
            return Err(IntegrityError::SequenceMismatch);
        }
        if frame.len() > MAX_FRAME_BYTES + HEADER_BYTES {
            return Err(IntegrityError::OversizedFrame);
        }
        message_mac(key, &self.session, sequence, frame)
            .verify_slice(tag)
            .map_err(|_| IntegrityError::InvalidTag)?;
        self.observation
            .observe(frame)
            .map_err(|error| match error {
                SessionError::InvalidEnvelope(error) => IntegrityError::Envelope(error),
                SessionError::DuplicateHello | SessionError::ExecutionForbidden => {
                    IntegrityError::ForbiddenKind
                }
                error => IntegrityError::Observation(error),
            })?;
        Ok(())
    }

    // @dev-id NOVA10-IPC-015
    // @purpose Host monotonic clock ile idle ve mutlak oturum omrunu sinirlar.
    // @reason Gec mesajlar veya saat gerilemesi anahtari canli tutmamali.
    // @contract Host must call tick; no autonomous timer, no process authority.
    pub fn tick(&mut self, now: Instant) -> Result<(), IntegrityError> {
        if self.key.is_none() {
            return Err(IntegrityError::Closed);
        }
        let reason = if now < self.last_tick {
            Some(IntegrityError::ClockRegression)
        } else if now.duration_since(self.started) >= MAX_OBSERVATION_LIFETIME {
            Some(IntegrityError::LifetimeExpired)
        } else if now.duration_since(self.last_progress) >= OBSERVATION_IDLE_TIMEOUT {
            Some(IntegrityError::IdleTimeout)
        } else {
            None
        };
        if let Some(reason) = reason {
            self.close();
            return Err(reason);
        }
        self.last_tick = now;
        Ok(())
    }

    pub fn is_closed(&self) -> bool {
        self.key.is_none()
    }

    pub fn close(&mut self) {
        self.key = None;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        auth_transcript::{HelloTranscript, ProofRole},
        encode_frame,
    };

    fn receiver(session: u8, challenge: u8, binding: u8) -> ObservationIntegrity {
        let transcript =
            HelloTranscript::new([session; 32], [challenge; 32], [binding; 32]).unwrap();
        ObservationIntegrity::from_verified(
            &[7; 32],
            &transcript.proof_input(ProofRole::Worker),
            [session; 32],
            Instant::now(),
        )
        .unwrap()
    }

    fn tag(receiver: &ObservationIntegrity, sequence: u64, frame: &[u8]) -> Field {
        message_mac(
            receiver.key.as_ref().unwrap(),
            &receiver.session,
            sequence,
            frame,
        )
        .finalize()
        .into_bytes()
        .into()
    }

    fn heartbeat() -> Vec<u8> {
        encode_frame("1\nHEARTBEAT\nhb-1\n").unwrap()
    }

    #[test]
    fn sequential_heartbeats_and_replay_close() {
        let mut receiver = receiver(1, 2, 3);
        for sequence in [1, 2] {
            let frame = encode_frame(&format!("1\nHEARTBEAT\nhb-{sequence}\n")).unwrap();
            let mac = tag(&receiver, sequence, &frame);
            assert_eq!(
                receiver.verify_heartbeat(Instant::now(), sequence, &frame, &mac),
                Ok(())
            );
        }
        let frame = heartbeat();
        let replay = tag(&receiver, 2, &frame);
        assert_eq!(
            receiver.verify_heartbeat(Instant::now(), 2, &frame, &replay),
            Err(IntegrityError::SequenceMismatch)
        );
        assert!(receiver.key.is_none());
        assert_eq!(
            receiver.verify_heartbeat(Instant::now(), 3, &frame, &replay),
            Err(IntegrityError::Closed)
        );
    }

    #[test]
    fn gap_and_tampering_are_terminal() {
        let frame = heartbeat();
        let mut gap = receiver(1, 2, 3);
        let mac = tag(&gap, 2, &frame);
        assert_eq!(
            gap.verify_heartbeat(Instant::now(), 2, &frame, &mac),
            Err(IntegrityError::SequenceMismatch)
        );
        let mut altered = receiver(1, 2, 3);
        let mac = tag(&altered, 1, &frame);
        let changed = encode_frame("1\nHEARTBEAT\nhb-2\n").unwrap();
        assert_eq!(
            altered.verify_heartbeat(Instant::now(), 1, &changed, &mac),
            Err(IntegrityError::InvalidTag)
        );
        assert!(gap.key.is_none() && altered.key.is_none());
    }

    #[test]
    fn all_transcript_fields_bind_the_derived_key() {
        let frame = heartbeat();
        let mac = tag(&receiver(1, 2, 3), 1, &frame);
        for (session, challenge, binding) in [(4, 2, 3), (1, 4, 3), (1, 2, 4)] {
            let mut changed = receiver(session, challenge, binding);
            assert_eq!(
                changed.verify_heartbeat(Instant::now(), 1, &frame, &mac),
                Err(IntegrityError::InvalidTag)
            );
            assert!(changed.key.is_none());
        }
    }

    #[test]
    fn even_valid_mac_cannot_admit_request_or_malformed_frame() {
        for kind in ["HELLO", "REQUEST", "RESULT", "ERROR"] {
            let mut receiver = receiver(1, 2, 3);
            let frame = encode_frame(&format!("1\n{kind}\nid\n")).unwrap();
            let mac = tag(&receiver, 1, &frame);
            assert_eq!(
                receiver.verify_heartbeat(Instant::now(), 1, &frame, &mac),
                Err(IntegrityError::ForbiddenKind)
            );
        }
        let mut receiver = receiver(1, 2, 3);
        let frame = [0; 3];
        let mac = tag(&receiver, 1, &frame);
        assert!(matches!(
            receiver.verify_heartbeat(Instant::now(), 1, &frame, &mac),
            Err(IntegrityError::Envelope(_))
        ));
        assert!(receiver.key.is_none());
    }

    #[test]
    fn oversized_and_short_mac_are_terminal() {
        let mut oversized = receiver(1, 2, 3);
        let frame = vec![0; MAX_FRAME_BYTES + HEADER_BYTES + 1];
        assert_eq!(
            oversized.verify_heartbeat(Instant::now(), 1, &frame, &[0; 32]),
            Err(IntegrityError::OversizedFrame)
        );
        let mut short = receiver(1, 2, 3);
        let frame = heartbeat();
        let mac = tag(&short, 1, &frame);
        assert_eq!(
            short.verify_heartbeat(Instant::now(), 1, &frame, &mac[..31]),
            Err(IntegrityError::InvalidTag)
        );
        assert!(oversized.key.is_none() && short.key.is_none());
    }

    #[test]
    fn valid_mac_with_repeated_request_id_is_terminal() {
        let mut receiver = receiver(1, 2, 3);
        let now = receiver.started;
        let frame = heartbeat();
        let first = tag(&receiver, 1, &frame);
        let second = tag(&receiver, 2, &frame);
        assert_eq!(receiver.verify_heartbeat(now, 1, &frame, &first), Ok(()));
        assert_eq!(
            receiver.verify_heartbeat(now, 2, &frame, &second),
            Err(IntegrityError::Observation(SessionError::ReplayedRequest))
        );
        assert!(receiver.key.is_none());
    }

    #[test]
    fn idle_deadline_and_clock_regression_drop_keys() {
        let mut idle = receiver(1, 2, 3);
        let now = idle.started;
        let frame = heartbeat();
        let mac = tag(&idle, 1, &frame);
        assert_eq!(
            idle.verify_heartbeat(now + OBSERVATION_IDLE_TIMEOUT, 1, &frame, &mac),
            Err(IntegrityError::IdleTimeout)
        );
        assert!(idle.key.is_none());
        assert_eq!(idle.tick(now), Err(IntegrityError::Closed));

        let mut regression = receiver(1, 2, 3);
        let now = regression.started;
        assert_eq!(regression.tick(now + Duration::from_secs(1)), Ok(()));
        assert_eq!(regression.tick(now), Err(IntegrityError::ClockRegression));
        assert!(regression.key.is_none());
    }

    #[test]
    fn heartbeat_refreshes_idle_but_not_absolute_lifetime() {
        let mut receiver = receiver(1, 2, 3);
        let start = receiver.started;
        for sequence in 1..=7 {
            let now = start + Duration::from_secs(sequence * 8);
            let frame = encode_frame(&format!("1\nHEARTBEAT\nhb-{sequence}\n")).unwrap();
            let mac = tag(&receiver, sequence, &frame);
            assert_eq!(
                receiver.verify_heartbeat(now, sequence, &frame, &mac),
                Ok(())
            );
        }
        assert_eq!(
            receiver.tick(start + MAX_OBSERVATION_LIFETIME),
            Err(IntegrityError::LifetimeExpired)
        );
        assert!(receiver.key.is_none());
    }

    #[test]
    fn budget_closes_without_sequence_wrap() {
        let mut receiver = receiver(1, 2, 3);
        for sequence in 1..=MAX_OBSERVED_MESSAGES as u64 {
            let frame = encode_frame(&format!("1\nHEARTBEAT\nhb-{sequence}\n")).unwrap();
            let mac = tag(&receiver, sequence, &frame);
            assert_eq!(
                receiver.verify_heartbeat(Instant::now(), sequence, &frame, &mac),
                Ok(())
            );
        }
        let frame = heartbeat();
        assert!(receiver.key.is_none());
        assert_eq!(
            receiver.verify_heartbeat(
                Instant::now(),
                MAX_OBSERVED_MESSAGES as u64 + 1,
                &frame,
                &[0; 32],
            ),
            Err(IntegrityError::Closed)
        );
    }
}
