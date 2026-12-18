// Dosya Yolu: REPO_ROOT/crates/nova10-ipc/src/message_integrity.rs
// Amac: Deneysel proof sonrasi iki yonlu heartbeat MAC ve sira kontrolu
// Modul - Rust
// Version: 0.1.3
// Aciklama: Yonlere ozel domain separation ve terminal hata politikasi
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
const HOST_KEY_DOMAIN: &[u8] = b"NOVA10/HOST-CHALLENGE-KEY/1\0";
const HOST_CHALLENGE_DOMAIN: &[u8] = b"NOVA10/HOST-CHALLENGE/1\0";
const STARTUP_DOMAIN: &[u8] = b"NOVA10/HOST-STARTUP-CONFIRM/1\0";
const RUNTIME_HOST_KEY_DOMAIN: &[u8] = b"NOVA10/RUNTIME-HOST-KEY/1\0";
const RUNTIME_WORKER_KEY_DOMAIN: &[u8] = b"NOVA10/RUNTIME-WORKER-KEY/1\0";
const RUNTIME_CHALLENGE_DOMAIN: &[u8] = b"NOVA10/RUNTIME-CHALLENGE/1\0";
const RUNTIME_REPLY_DOMAIN: &[u8] = b"NOVA10/RUNTIME-REPLY/1\0";
pub const CHALLENGE_PACKET_BYTES: usize = AUTH_FIELD_BYTES * 2;
/// Experimental limits, not production configuration defaults.
pub const OBSERVATION_IDLE_TIMEOUT: Duration = Duration::from_secs(10);
pub const MAX_OBSERVATION_LIFETIME: Duration = Duration::from_secs(60);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum IntegrityError {
    Closed,
    SequenceMismatch,
    OversizedFrame,
    InvalidTag,
    InvalidChallenge,
    ChallengePending,
    ChallengeMismatch,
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
    host_key: Option<Zeroizing<Vec<u8>>>,
    pending_challenge: Option<Field>,
    session: Field,
    next_sequence: u64,
    observation: WorkerObservation,
    started: Instant,
    last_progress: Instant,
    last_tick: Instant,
}

/// Normal observation continuity only. Separate keys from diagnostic
/// observation; sequence never wraps. The trusted native owner enforces
/// per-pulse deadlines and child identity. No task frames or capability API.
#[must_use]
pub struct RuntimeIntegrity {
    host_key: Zeroizing<Vec<u8>>,
    worker_key: Zeroizing<Vec<u8>>,
    session: Field,
    sequence: u64,
    pending: Option<Field>,
    closed: bool,
}

fn runtime_key(key: &[u8], domain: &[u8], session: &Field) -> Zeroizing<Vec<u8>> {
    let mut mac = HmacSha256::new_from_slice(key).expect("HMAC accepts fixed key");
    mac.update(domain);
    mac.update(session);
    Zeroizing::new(mac.finalize().into_bytes().to_vec())
}

fn runtime_mac(
    key: &[u8],
    domain: &[u8],
    session: &Field,
    sequence: u64,
    nonce: &Field,
) -> HmacSha256 {
    let mut mac = HmacSha256::new_from_slice(key).expect("HMAC accepts fixed key");
    mac.update(domain);
    mac.update(&PROTOCOL_VERSION.to_be_bytes());
    mac.update(session);
    mac.update(&sequence.to_be_bytes());
    mac.update(nonce);
    mac
}

impl RuntimeIntegrity {
    // @dev-id NOVA10-IPC-RUNTIME-PULSE-001
    // @purpose Sign one liveness challenge for the original normal worker.
    // @contract Caller bounds IO; any invalid transition is terminal.
    pub fn challenge(
        &mut self,
        nonce: Field,
    ) -> Result<[u8; CHALLENGE_PACKET_BYTES], IntegrityError> {
        if self.closed {
            return Err(IntegrityError::Closed);
        }
        if self.pending.is_some() || nonce.iter().all(|&byte| byte == 0) {
            self.closed = true;
            return Err(IntegrityError::InvalidChallenge);
        }
        let tag = runtime_mac(
            &self.host_key,
            RUNTIME_CHALLENGE_DOMAIN,
            &self.session,
            self.sequence,
            &nonce,
        )
        .finalize()
        .into_bytes();
        let mut packet = [0; CHALLENGE_PACKET_BYTES];
        packet[..AUTH_FIELD_BYTES].copy_from_slice(&nonce);
        packet[AUTH_FIELD_BYTES..].copy_from_slice(&tag);
        self.pending = Some(nonce);
        Ok(packet)
    }

    pub fn verify_reply(&mut self, reply: &[u8]) -> Result<(), IntegrityError> {
        if self.closed {
            return Err(IntegrityError::Closed);
        }
        let Some(nonce) = self.pending.take() else {
            self.closed = true;
            return Err(IntegrityError::ChallengeMismatch);
        };
        if runtime_mac(
            &self.worker_key,
            RUNTIME_REPLY_DOMAIN,
            &self.session,
            self.sequence,
            &nonce,
        )
        .verify_slice(reply)
        .is_err()
        {
            self.closed = true;
            return Err(IntegrityError::InvalidTag);
        }
        let Some(next) = self.sequence.checked_add(1) else {
            self.closed = true;
            return Err(IntegrityError::SequenceMismatch);
        };
        self.sequence = next;
        Ok(())
    }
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
        let mut host_mac = HmacSha256::new_from_slice(key).map_err(|_| ProofError::InvalidKey)?;
        host_mac.update(HOST_KEY_DOMAIN);
        host_mac.update(proof_input);
        let host_key = Zeroizing::new(host_mac.finalize().into_bytes().to_vec());
        Ok(Self {
            key: Some(derived),
            host_key: Some(host_key),
            pending_challenge: None,
            session,
            next_sequence: 1,
            observation: WorkerObservation::after_verified_proof(),
            started: now,
            last_progress: now,
            last_tick: now,
        })
    }

    // @dev-id NOVA10-IPC-STARTUP-001
    // @purpose Confirm the verified startup proof before normal observation.
    // @contract Consumes the verifier; not a heartbeat or task capability.
    pub fn startup_confirmation(
        mut self,
        now: Instant,
        nonce: &Field,
    ) -> Result<[u8; CHALLENGE_PACKET_BYTES], IntegrityError> {
        self.tick(now)?;
        if self.pending_challenge.is_some()
            || self.next_sequence != 1
            || nonce.iter().all(|&byte| byte == 0)
        {
            return Err(IntegrityError::InvalidChallenge);
        }
        let key = self.host_key.as_ref().ok_or(IntegrityError::Closed)?;
        let mut mac = HmacSha256::new_from_slice(key).expect("HMAC accepts fixed key");
        mac.update(STARTUP_DOMAIN);
        mac.update(&PROTOCOL_VERSION.to_be_bytes());
        mac.update(&self.session);
        mac.update(nonce);
        let mut packet = [0; CHALLENGE_PACKET_BYTES];
        packet[..AUTH_FIELD_BYTES].copy_from_slice(nonce);
        packet[AUTH_FIELD_BYTES..].copy_from_slice(&mac.finalize().into_bytes());
        self.close();
        Ok(packet)
    }

    /// Derive distinct runtime liveness keys from a verified startup proof.
    /// Consumes diagnostic integrity and preserves all diagnostic limits.
    pub fn runtime_confirmation(
        self,
        now: Instant,
        nonce: &Field,
    ) -> Result<([u8; CHALLENGE_PACKET_BYTES], RuntimeIntegrity), IntegrityError> {
        let host_key = self.host_key.as_ref().ok_or(IntegrityError::Closed)?;
        let worker_key = self.key.as_ref().ok_or(IntegrityError::Closed)?;
        let peer = RuntimeIntegrity {
            host_key: runtime_key(host_key, RUNTIME_HOST_KEY_DOMAIN, &self.session),
            worker_key: runtime_key(worker_key, RUNTIME_WORKER_KEY_DOMAIN, &self.session),
            session: self.session,
            sequence: 1,
            pending: None,
            closed: false,
        };
        let packet = self.startup_confirmation(now, nonce)?;
        Ok((packet, peer))
    }

    // @dev-id NOVA10-IPC-HOST-001
    // @purpose Authenticate the next host heartbeat challenge using a distinct key.
    // @contract One outstanding fixed-size challenge; no arbitrary message signing.
    pub fn challenge_packet(
        &mut self,
        now: Instant,
        nonce: &Field,
    ) -> Result<[u8; CHALLENGE_PACKET_BYTES], IntegrityError> {
        self.tick(now)?;
        if self.pending_challenge.is_some() {
            self.close();
            return Err(IntegrityError::ChallengePending);
        }
        if nonce.iter().all(|&byte| byte == 0) {
            self.close();
            return Err(IntegrityError::InvalidChallenge);
        }
        let key = self.host_key.as_ref().ok_or(IntegrityError::Closed)?;
        let mut mac = HmacSha256::new_from_slice(key).expect("HMAC accepts fixed key");
        mac.update(HOST_CHALLENGE_DOMAIN);
        mac.update(&PROTOCOL_VERSION.to_be_bytes());
        mac.update(&self.session);
        mac.update(&self.next_sequence.to_be_bytes());
        mac.update(nonce);
        let mut packet = [0; CHALLENGE_PACKET_BYTES];
        packet[..AUTH_FIELD_BYTES].copy_from_slice(nonce);
        packet[AUTH_FIELD_BYTES..].copy_from_slice(&mac.finalize().into_bytes());
        self.pending_challenge = Some(*nonce);
        Ok(packet)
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
            self.pending_challenge = None;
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
        if let Some(nonce) = self.pending_challenge {
            let id: String = nonce.iter().map(|byte| format!("{byte:02x}")).collect();
            let expected = format!("{PROTOCOL_VERSION}\nHEARTBEAT\n{id}\n");
            if !crate::decode_frame(frame).is_ok_and(|body| body == expected) {
                return Err(IntegrityError::ChallengeMismatch);
            }
        }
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
        self.host_key = None;
        self.pending_challenge = None;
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
    fn startup_confirmation_matches_independent_python_vector() {
        let receiver = receiver(1, 2, 3);
        let now = receiver.started;
        let packet = receiver.startup_confirmation(now, &[4; 32]).unwrap();
        let hex: String = packet.iter().map(|byte| format!("{byte:02x}")).collect();
        assert_eq!(
            hex,
            concat!(
                "0404040404040404040404040404040404040404040404040404040404040404",
                "569713a78fc842f109de892cb33f0c1104eb521a8992f1c85b9cbf17cc431e69"
            )
        );
    }

    #[test]
    fn runtime_pulse_matches_independent_python_vector_and_rejects_replay() {
        let receiver = receiver(1, 2, 3);
        let now = receiver.started;
        let (_, mut peer) = receiver.runtime_confirmation(now, &[4; 32]).unwrap();
        let packet = peer.challenge([4; 32]).unwrap();
        let hex: String = packet.iter().map(|byte| format!("{byte:02x}")).collect();
        assert_eq!(
            hex,
            concat!(
                "0404040404040404040404040404040404040404040404040404040404040404",
                "3a88bb1f158c7c99581254d562c281a862659236dc4729007646ef4393254ac5"
            )
        );
        let expected = runtime_mac(
            &peer.worker_key,
            RUNTIME_REPLY_DOMAIN,
            &peer.session,
            1,
            &[4; 32],
        )
        .finalize()
        .into_bytes();
        let hex: String = expected.iter().map(|byte| format!("{byte:02x}")).collect();
        assert_eq!(
            hex,
            "75fcf0ebc0f9ec2df07a978477126116bf2d2f26abaa23dfaa26668191ddf778"
        );
        peer.verify_reply(&expected).unwrap();
        peer.challenge([5; 32]).unwrap();
        assert_eq!(
            peer.verify_reply(&expected),
            Err(IntegrityError::InvalidTag)
        );
        assert_eq!(peer.challenge([6; 32]), Err(IntegrityError::Closed));
    }

    #[test]
    fn host_challenge_matches_independent_python_vector() {
        let mut receiver = receiver(1, 2, 3);
        let now = receiver.started;
        let packet = receiver.challenge_packet(now, &[4; 32]).unwrap();
        let hex: String = packet.iter().map(|byte| format!("{byte:02x}")).collect();
        assert_eq!(
            hex,
            concat!(
                "0404040404040404040404040404040404040404040404040404040404040404",
                "cccc5c95b6a3a1d3eb53d135c71ca2f0e4b7eab4892d1c547d99436d4dcd8518"
            )
        );
        let frame = encode_frame(&format!("1\nHEARTBEAT\n{}\n", "04".repeat(32))).unwrap();
        let reply = tag(&receiver, 1, &frame);
        receiver.verify_heartbeat(now, 1, &frame, &reply).unwrap();
        assert!(receiver.pending_challenge.is_none());
        assert_ne!(receiver.challenge_packet(now, &[5; 32]).unwrap(), packet);
    }

    #[test]
    fn second_outstanding_challenge_closes_both_keys() {
        let mut receiver = receiver(1, 2, 3);
        let now = receiver.started;
        receiver.challenge_packet(now, &[4; 32]).unwrap();
        assert_eq!(
            receiver.challenge_packet(now, &[5; 32]),
            Err(IntegrityError::ChallengePending)
        );
        assert!(receiver.key.is_none() && receiver.host_key.is_none());
        assert!(receiver.pending_challenge.is_none());
    }

    #[test]
    fn valid_worker_mac_for_wrong_challenge_closes_both_keys() {
        let mut receiver = receiver(1, 2, 3);
        let now = receiver.started;
        receiver.challenge_packet(now, &[4; 32]).unwrap();
        let frame = encode_frame(&format!("1\nHEARTBEAT\n{}\n", "05".repeat(32))).unwrap();
        let reply = tag(&receiver, 1, &frame);
        assert_eq!(
            receiver.verify_heartbeat(now, 1, &frame, &reply),
            Err(IntegrityError::ChallengeMismatch)
        );
        assert!(receiver.key.is_none() && receiver.host_key.is_none());
    }

    #[test]
    fn host_challenge_rejects_zero_nonce_and_expiry() {
        let mut zero = receiver(1, 2, 3);
        assert_eq!(
            zero.challenge_packet(zero.started, &[0; 32]),
            Err(IntegrityError::InvalidChallenge)
        );
        assert!(zero.host_key.is_none());
        let mut expired = receiver(1, 2, 3);
        assert_eq!(
            expired.challenge_packet(expired.started + OBSERVATION_IDLE_TIMEOUT, &[4; 32]),
            Err(IntegrityError::IdleTimeout)
        );
        assert!(expired.host_key.is_none());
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
