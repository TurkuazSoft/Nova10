// Dosya Yolu: REPO_ROOT/crates/nova10-ipc/src/auth_proof.rs
// Amac: Deneysel host proof registry ve secret yasam dongusu
// Modul - Rust
// Version: 0.1.0
// Aciklama: Oturuma bagli tek deneme, HMAC ve zeroizing owned buffer
// Bagimli Oldugu Katman: IPC | Crypto

//! Opt-in proof verification only. No peer attestation, key distribution,
//! authenticated transport or execution authority. Trusted host inputs only.

use crate::{
    auth_transcript::{HelloTranscript, AUTH_FIELD_BYTES},
    challenge::{ChallengeError, ChallengeRegistry},
    message_integrity::ObservationIntegrity,
};
use hmac::{Hmac, Mac};
use sha2::Sha256;
use std::{
    collections::HashMap,
    time::{Duration, Instant},
};
use zeroize::Zeroizing;

const KEY_BYTES: usize = 32;
type Field = [u8; AUTH_FIELD_BYTES];
type HmacSha256 = Hmac<Sha256>;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ProofError {
    Entropy,
    InvalidKey,
    Challenge(ChallengeError),
    InvalidProof,
    InvariantViolation,
}

/// Non-cloneable owned key. No Debug or key export method.
/// The owned buffer is zeroized on drop, not all provider-internal copies.
#[must_use]
pub struct LaunchKey(Zeroizing<Vec<u8>>);

impl LaunchKey {
    pub fn generate() -> Result<Self, ProofError> {
        Self::generate_with(|buffer| getrandom::fill(buffer).map_err(|_| ProofError::Entropy))
    }

    // @dev-id NOVA10-IPC-009
    // @purpose Entropy dogrudan zeroizing heap buffer'a yazilir.
    // @reason Partial entropy failure canli key olusturmamali.
    // @contract No memory-lock or complete provider erasure guarantee.
    fn generate_with(
        fill: impl FnOnce(&mut [u8]) -> Result<(), ProofError>,
    ) -> Result<Self, ProofError> {
        let mut key = Zeroizing::new(vec![0; KEY_BYTES]);
        fill(&mut key)?;
        Self::from_owned(key)
    }

    /// Trusted host bootstrap input only. Ownership transfers into this type.
    pub fn from_owned(key: Zeroizing<Vec<u8>>) -> Result<Self, ProofError> {
        if key.len() != KEY_BYTES || key.iter().all(|&byte| byte == 0) {
            return Err(ProofError::InvalidKey);
        }
        Ok(Self(key))
    }
}

/// One host-owned registry binds the key to the same session as the transcript.
/// No authentication token is returned. The host must drive tick for idle expiry.
#[must_use]
pub struct ProofRegistry {
    challenges: ChallengeRegistry,
    keys: HashMap<Field, LaunchKey>,
}

impl ProofRegistry {
    pub fn new(now: Instant) -> Self {
        Self {
            challenges: ChallengeRegistry::new(now),
            keys: HashMap::new(),
        }
    }

    fn challenge_result<T>(&mut self, result: Result<T, ChallengeError>) -> Result<T, ProofError> {
        if matches!(
            &result,
            Err(ChallengeError::Closed | ChallengeError::ClockRegression)
        ) {
            self.keys.clear();
        }
        result.map_err(ProofError::Challenge)
    }

    // @dev-id NOVA10-IPC-011
    // @purpose Challenge ve launch key ayni registry oturumuna baglanir.
    // @reason Farkli oturumun anahtari proof icin secilememeli.
    // @contract Trusted host owns registry and supplies qualified binding.
    pub fn issue(
        &mut self,
        now: Instant,
        transcript: HelloTranscript,
        key: LaunchKey,
        lifetime: Duration,
    ) -> Result<(), ProofError> {
        self.tick(now)?;
        let (session, _) = transcript.identifiers();
        let result = self.challenges.issue(now, transcript, lifetime);
        self.challenge_result(result)?;
        if self.keys.insert(session, key).is_some() {
            self.close();
            return Err(ProofError::InvariantViolation);
        }
        Ok(())
    }

    // @dev-id NOVA10-IPC-010
    // @purpose Anahtar ve challenge proof dogrulamasindan once tuketilir.
    // @reason Tekrar deneme ve oturumlar arasi key secimi engellenir.
    // @contract MAC verdict only; not peer identity or capability admission.
    pub fn verify_once(
        &mut self,
        now: Instant,
        session: Field,
        proof: &[u8],
    ) -> Result<(), ProofError> {
        self.consume_verified(now, session, proof).map(|_| ())
    }

    /// Experimental follow-on integrity verifier, not an authenticated
    /// transport or a permission to execute a request.
    pub fn verify_once_for_observation(
        &mut self,
        now: Instant,
        session: Field,
        proof: &[u8],
    ) -> Result<ObservationIntegrity, ProofError> {
        let (key, input) = self.consume_verified(now, session, proof)?;
        ObservationIntegrity::from_verified(&key.0, &input, session, now)
    }

    fn consume_verified(
        &mut self,
        now: Instant,
        session: Field,
        proof: &[u8],
    ) -> Result<(LaunchKey, Vec<u8>), ProofError> {
        let key = self.keys.remove(&session);
        let result = self.challenges.take_worker_input(now, session);
        let input = self.challenge_result(result)?;
        let Some(key) = key else {
            self.close();
            return Err(ProofError::InvariantViolation);
        };
        let mut mac = HmacSha256::new_from_slice(&key.0).map_err(|_| ProofError::InvalidKey)?;
        mac.update(&input);
        mac.verify_slice(proof)
            .map_err(|_| ProofError::InvalidProof)?;
        Ok((key, input))
    }

    pub fn tick(&mut self, now: Instant) -> Result<(), ProofError> {
        let result = self.challenges.expire(now);
        for session in self.challenge_result(result)? {
            self.keys.remove(&session);
        }
        Ok(())
    }

    pub fn cancel(&mut self, now: Instant, session: Field) -> Result<(), ProofError> {
        self.keys.remove(&session);
        let result = self.challenges.cancel(now, session);
        self.challenge_result(result)
    }

    pub fn close(&mut self) {
        self.challenges.close();
        self.keys.clear();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::auth_transcript::ProofRole;

    const TTL: Duration = Duration::from_secs(5);

    fn transcript(session: u8, challenge: u8) -> HelloTranscript {
        HelloTranscript::new([session; 32], [challenge; 32], [3; 32]).unwrap()
    }

    fn proof(key: &LaunchKey, transcript: &HelloTranscript) -> [u8; KEY_BYTES] {
        let mut mac = HmacSha256::new_from_slice(&key.0).unwrap();
        mac.update(&transcript.proof_input(ProofRole::Worker));
        mac.finalize().into_bytes().into()
    }

    fn fixture_key(byte: u8) -> LaunchKey {
        LaunchKey::from_owned(Zeroizing::new(vec![byte; KEY_BYTES])).unwrap()
    }

    #[test]
    fn generated_key_is_consumed_after_valid_proof() {
        let now = Instant::now();
        let mut registry = ProofRegistry::new(now);
        let key = LaunchKey::generate().unwrap();
        let proof = proof(&key, &transcript(1, 2));
        registry.issue(now, transcript(1, 2), key, TTL).unwrap();
        assert_eq!(registry.verify_once(now, [1; 32], &proof), Ok(()));
        assert!(registry.keys.is_empty());
        assert_eq!(
            registry.verify_once(now, [1; 32], &proof),
            Err(ProofError::Challenge(ChallengeError::UnknownOrConsumed))
        );
    }

    #[test]
    fn follow_on_verifier_requires_valid_single_use_proof() {
        let now = Instant::now();
        let mut registry = ProofRegistry::new(now);
        let key = fixture_key(7);
        let tag = proof(&key, &transcript(1, 2));
        registry.issue(now, transcript(1, 2), key, TTL).unwrap();
        let mut verifier = registry
            .verify_once_for_observation(now, [1; 32], &tag)
            .unwrap();
        let frame = crate::encode_frame("1\nHEARTBEAT\nhb-1\n").unwrap();
        // Independent Python stdlib HMAC vector, not generated by this verifier.
        let heartbeat_tag = [
            0xfe, 0x2d, 0x8d, 0xc1, 0xff, 0xa5, 0x3c, 0x59, 0x10, 0xa9, 0xcc, 0xec, 0xa3, 0xfd,
            0x7d, 0xb4, 0x45, 0x22, 0x8a, 0xbb, 0x87, 0xa6, 0xf8, 0xc9, 0xd4, 0x14, 0xbe, 0x12,
            0x67, 0x0e, 0x9a, 0xaf,
        ];
        assert_eq!(
            verifier.verify_heartbeat(now, 1, &frame, &heartbeat_tag),
            Ok(())
        );
        assert!(registry.keys.is_empty());
        assert!(matches!(
            registry.verify_once_for_observation(now, [1; 32], &tag),
            Err(ProofError::Challenge(ChallengeError::UnknownOrConsumed))
        ));
        registry
            .issue(now, transcript(4, 5), fixture_key(7), TTL)
            .unwrap();
        assert!(matches!(
            registry.verify_once_for_observation(now, [4; 32], &tag),
            Err(ProofError::InvalidProof)
        ));
        assert!(registry.keys.is_empty());
    }

    #[test]
    fn wrong_session_key_and_bad_proof_are_terminal() {
        let now = Instant::now();
        let mut registry = ProofRegistry::new(now);
        let first = fixture_key(7);
        let second = fixture_key(8);
        let wrong = proof(&first, &transcript(4, 5));
        let valid = proof(&first, &transcript(1, 2));
        registry.issue(now, transcript(1, 2), first, TTL).unwrap();
        registry.issue(now, transcript(4, 5), second, TTL).unwrap();
        assert_eq!(
            registry.verify_once(now, [4; 32], &wrong),
            Err(ProofError::InvalidProof)
        );
        assert!(!registry.keys.contains_key(&[4; 32]));
        assert_eq!(
            registry.verify_once(now, [4; 32], &wrong),
            Err(ProofError::Challenge(ChallengeError::UnknownOrConsumed))
        );
        assert_eq!(registry.verify_once(now, [1; 32], &valid), Ok(()));
        assert!(registry.keys.is_empty());
    }

    #[test]
    fn expiry_and_idle_tick_drop_keys() {
        let now = Instant::now();
        let mut registry = ProofRegistry::new(now);
        let key = fixture_key(7);
        let valid = proof(&key, &transcript(1, 2));
        registry.issue(now, transcript(1, 2), key, TTL).unwrap();
        registry
            .issue(now, transcript(4, 5), fixture_key(8), TTL)
            .unwrap();
        assert_eq!(
            registry.verify_once(now + TTL, [1; 32], &valid),
            Err(ProofError::Challenge(ChallengeError::Expired))
        );
        registry.tick(now + TTL).unwrap();
        assert!(registry.keys.is_empty());
    }

    #[test]
    fn cancellation_and_regression_clear_secrets() {
        let now = Instant::now();
        let mut registry = ProofRegistry::new(now);
        registry
            .issue(now, transcript(1, 2), fixture_key(7), TTL)
            .unwrap();
        registry
            .issue(now, transcript(4, 5), fixture_key(8), TTL)
            .unwrap();
        registry.cancel(now, [1; 32]).unwrap();
        assert_eq!(registry.keys.len(), 1);
        registry.tick(now + Duration::from_secs(1)).unwrap();
        assert_eq!(
            registry.tick(now),
            Err(ProofError::Challenge(ChallengeError::ClockRegression))
        );
        assert!(registry.keys.is_empty());
        assert_eq!(
            registry.issue(now + TTL, transcript(6, 7), fixture_key(9), TTL),
            Err(ProofError::Challenge(ChallengeError::Closed))
        );
    }

    #[test]
    fn failed_entropy_and_invalid_keys_are_rejected() {
        let partial = LaunchKey::generate_with(|buffer| {
            buffer[0] = 1;
            Err(ProofError::Entropy)
        });
        assert!(matches!(partial, Err(ProofError::Entropy)));
        assert!(matches!(
            LaunchKey::generate_with(|_| Ok(())),
            Err(ProofError::InvalidKey)
        ));
        assert!(matches!(
            LaunchKey::from_owned(Zeroizing::new(vec![1; 31])),
            Err(ProofError::InvalidKey)
        ));
    }

    #[test]
    fn repeated_issue_cannot_replace_pending_key() {
        let now = Instant::now();
        let mut registry = ProofRegistry::new(now);
        let key = fixture_key(7);
        let valid = proof(&key, &transcript(1, 2));
        registry.issue(now, transcript(1, 2), key, TTL).unwrap();
        assert_eq!(
            registry.issue(now, transcript(1, 4), fixture_key(8), TTL),
            Err(ProofError::Challenge(ChallengeError::ReusedIdentifier))
        );
        assert_eq!(registry.verify_once(now, [1; 32], &valid), Ok(()));
    }
}
