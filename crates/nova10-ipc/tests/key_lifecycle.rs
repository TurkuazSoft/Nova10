// Dosya Yolu: REPO_ROOT/crates/nova10-ipc/tests/key_lifecycle.rs
// Amac: Tek kullanimlik secret key yasam dongusu aday testi
// Modul - Rust
// Version: 0.1.0
// Aciklama: OS entropy, heap zeroize, terminal proof ve revoke
// Bagimli Oldugu Katman: IPC | Test

use hmac::{Hmac, Mac};
use nova10_ipc::{
    auth_transcript::{HelloTranscript, ProofRole, AUTH_FIELD_BYTES},
    challenge::{ChallengeError, ChallengeRegistry},
};
use sha2::Sha256;
use std::time::{Duration, Instant};
use zeroize::Zeroizing;

const KEY_BYTES: usize = 32;
type HmacSha256 = Hmac<Sha256>;

#[derive(Debug, PartialEq, Eq)]
enum KeyError {
    Entropy,
    InvalidKey,
    Consumed,
    Challenge(ChallengeError),
    InvalidProof,
}

// Test-only candidate: no key export, Clone, Debug or public API.
struct OneAttemptKey {
    key: Option<Zeroizing<Vec<u8>>>,
}

impl OneAttemptKey {
    fn generate() -> Result<Self, KeyError> {
        Self::generate_with(|buffer| getrandom::fill(buffer).map_err(|_| KeyError::Entropy))
    }

    // @dev-id NOVA10-IPC-009
    // @purpose Entropy dogrudan zeroizing heap buffer'a yazilir.
    // @reason Stack key kopyalarini ve partial failure riskini azaltir.
    // @contract Test only; no production key distribution or memory-lock guarantee.
    fn generate_with(
        fill: impl FnOnce(&mut [u8]) -> Result<(), KeyError>,
    ) -> Result<Self, KeyError> {
        let mut key = Zeroizing::new(vec![0; KEY_BYTES]);
        fill(&mut key)?;
        if key.iter().all(|&byte| byte == 0) {
            return Err(KeyError::InvalidKey);
        }
        Ok(Self { key: Some(key) })
    }

    // @dev-id NOVA10-IPC-010
    // @purpose Anahtari proof denemesinden once tuketir.
    // @reason Basarili veya basarisiz proof tekrar kullanilamamali.
    // @contract Key erasure is best effort for owned buffer, not all HMAC copies.
    fn verify_once(
        &mut self,
        registry: &mut ChallengeRegistry,
        now: Instant,
        session: [u8; AUTH_FIELD_BYTES],
        proof: &[u8],
    ) -> Result<(), KeyError> {
        let key = self.key.take().ok_or(KeyError::Consumed)?;
        let input = registry
            .take_worker_input(now, session)
            .map_err(KeyError::Challenge)?;
        let mut mac = HmacSha256::new_from_slice(&key).map_err(|_| KeyError::InvalidKey)?;
        mac.update(&input);
        mac.verify_slice(proof).map_err(|_| KeyError::InvalidProof)
    }

    fn revoke(&mut self) {
        drop(self.key.take());
    }
}

fn fixture(now: Instant) -> (HelloTranscript, ChallengeRegistry) {
    let transcript = HelloTranscript::new([1; 32], [2; 32], [3; 32]).unwrap();
    let mut registry = ChallengeRegistry::new(now);
    registry
        .issue(
            now,
            HelloTranscript::new([1; 32], [2; 32], [3; 32]).unwrap(),
            Duration::from_secs(5),
        )
        .unwrap();
    (transcript, registry)
}

fn fixture_proof(key: &OneAttemptKey, transcript: &HelloTranscript) -> [u8; KEY_BYTES] {
    let mut mac = HmacSha256::new_from_slice(key.key.as_ref().unwrap()).unwrap();
    mac.update(&transcript.proof_input(ProofRole::Worker));
    mac.finalize().into_bytes().into()
}

#[test]
fn os_generated_key_accepts_only_one_valid_proof() {
    let now = Instant::now();
    let mut key = OneAttemptKey::generate().unwrap();
    let (transcript, mut registry) = fixture(now);
    let proof = fixture_proof(&key, &transcript);
    assert_eq!(key.verify_once(&mut registry, now, [1; 32], &proof), Ok(()));
    assert!(key.key.is_none());
    assert_eq!(
        key.verify_once(&mut registry, now, [1; 32], &proof),
        Err(KeyError::Consumed)
    );
}

#[test]
fn failed_proof_consumes_key_and_challenge() {
    let now = Instant::now();
    let mut key = OneAttemptKey::generate().unwrap();
    let (transcript, mut registry) = fixture(now);
    let mut proof = fixture_proof(&key, &transcript);
    proof[0] ^= 1;
    assert_eq!(
        key.verify_once(&mut registry, now, [1; 32], &proof),
        Err(KeyError::InvalidProof)
    );
    assert!(key.key.is_none());
    assert_eq!(
        registry.take_worker_input(now, [1; 32]),
        Err(ChallengeError::UnknownOrConsumed)
    );
}

#[test]
fn partial_entropy_failure_and_zero_key_are_rejected() {
    let partial = OneAttemptKey::generate_with(|buffer| {
        buffer[0] = 1;
        Err(KeyError::Entropy)
    });
    assert!(matches!(partial, Err(KeyError::Entropy)));
    assert!(matches!(
        OneAttemptKey::generate_with(|_| Ok(())),
        Err(KeyError::InvalidKey)
    ));
}

#[test]
fn expiry_consumes_key_and_revocation_is_terminal() {
    let now = Instant::now();
    let mut key = OneAttemptKey::generate().unwrap();
    let (transcript, mut registry) = fixture(now);
    let proof = fixture_proof(&key, &transcript);
    assert_eq!(
        key.verify_once(&mut registry, now + Duration::from_secs(5), [1; 32], &proof),
        Err(KeyError::Challenge(ChallengeError::Expired))
    );
    assert!(key.key.is_none());

    let mut revoked = OneAttemptKey::generate().unwrap();
    revoked.revoke();
    revoked.revoke();
    assert_eq!(
        revoked.verify_once(&mut registry, now, [1; 32], &proof),
        Err(KeyError::Consumed)
    );
}
