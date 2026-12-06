// Dosya Yolu: REPO_ROOT/crates/nova10-ipc/src/challenge.rs
// Amac: Tek kullanimlik challenge yasam dongusu
// Modul - Rust
// Version: 0.1.0
// Aciklama: Monotonik sure, sinirli replay gecmisi, tek deneme
// Bagimli Oldugu Katman: IPC

use crate::auth_transcript::{HelloTranscript, ProofRole, AUTH_FIELD_BYTES};
use std::{
    collections::{HashMap, HashSet},
    time::{Duration, Instant},
};

type Field = [u8; AUTH_FIELD_BYTES];
pub const MAX_ISSUED_CHALLENGES: usize = 1024;
pub const MAX_CHALLENGE_LIFETIME: Duration = Duration::from_secs(60);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ChallengeError {
    Closed,
    ClockRegression,
    InvalidLifetime,
    ReusedIdentifier,
    CapacityReached,
    UnknownOrConsumed,
    Expired,
}

struct Pending {
    transcript: HelloTranscript,
    issued: Instant,
    lifetime: Duration,
}

/// Host-owned in-memory policy. This does not generate randomness, verify
/// cryptographic proofs, authenticate peers or grant execution authority.
/// History is retained for this registry's lifetime, never evicted.
pub struct ChallengeRegistry {
    seen: HashSet<Field>,
    pending: HashMap<Field, Pending>,
    last_tick: Instant,
    closed: bool,
}

impl ChallengeRegistry {
    pub fn new(now: Instant) -> Self {
        Self {
            seen: HashSet::new(),
            pending: HashMap::new(),
            last_tick: now,
            closed: false,
        }
    }

    fn check_time(&mut self, now: Instant) -> Result<(), ChallengeError> {
        if self.closed {
            return Err(ChallengeError::Closed);
        }
        if now < self.last_tick {
            self.close();
            return Err(ChallengeError::ClockRegression);
        }
        self.last_tick = now;
        Ok(())
    }

    // @dev-id NOVA10-IPC-007
    // @purpose Session ve challenge kimliklerini tek registry icinde ayirir.
    // @reason Eski kimliklerin yeniden verilmesini ve sinirsiz bellek kullanimini engeller.
    // @contract Trusted host inputs; caller must provide CSPRNG and OS binding.
    pub fn issue(
        &mut self,
        now: Instant,
        transcript: HelloTranscript,
        lifetime: Duration,
    ) -> Result<(), ChallengeError> {
        self.check_time(now)?;
        if lifetime.is_zero() || lifetime > MAX_CHALLENGE_LIFETIME {
            return Err(ChallengeError::InvalidLifetime);
        }
        let (session, challenge) = transcript.identifiers();
        if self.seen.contains(&session) || self.seen.contains(&challenge) {
            return Err(ChallengeError::ReusedIdentifier);
        }
        if self.seen.len() / 2 >= MAX_ISSUED_CHALLENGES {
            return Err(ChallengeError::CapacityReached);
        }
        self.seen.insert(session);
        self.seen.insert(challenge);
        self.pending.insert(
            session,
            Pending {
                transcript,
                issued: now,
                lifetime,
            },
        );
        Ok(())
    }

    // @dev-id NOVA10-IPC-008
    // @purpose Proof girdisini tek deneme icin tuketir.
    // @reason Basarisiz proof bile challenge tekrarina izin vermemeli.
    // @contract Consume before verification; returned bytes are not verified evidence.
    pub fn take_worker_input(
        &mut self,
        now: Instant,
        session: Field,
    ) -> Result<Vec<u8>, ChallengeError> {
        self.check_time(now)?;
        let pending = self
            .pending
            .remove(&session)
            .ok_or(ChallengeError::UnknownOrConsumed)?;
        if now.duration_since(pending.issued) >= pending.lifetime {
            return Err(ChallengeError::Expired);
        }
        Ok(pending.transcript.proof_input(ProofRole::Worker))
    }

    pub fn cancel(&mut self, now: Instant, session: Field) -> Result<(), ChallengeError> {
        self.check_time(now)?;
        self.pending
            .remove(&session)
            .map(|_| ())
            .ok_or(ChallengeError::UnknownOrConsumed)
    }

    #[cfg(feature = "experimental-auth")]
    pub(crate) fn expire(&mut self, now: Instant) -> Result<Vec<Field>, ChallengeError> {
        self.check_time(now)?;
        let expired: Vec<Field> = self
            .pending
            .iter()
            .filter(|(_, pending)| now.duration_since(pending.issued) >= pending.lifetime)
            .map(|(session, _)| *session)
            .collect();
        for session in &expired {
            self.pending.remove(session);
        }
        Ok(expired)
    }

    pub fn close(&mut self) {
        self.closed = true;
        self.pending.clear();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const TTL: Duration = Duration::from_secs(5);

    fn transcript(session: u8, challenge: u8) -> HelloTranscript {
        HelloTranscript::new([session; 32], [challenge; 32], [255; 32]).unwrap()
    }

    #[test]
    fn consumes_before_any_proof_verdict() {
        let now = Instant::now();
        let mut registry = ChallengeRegistry::new(now);
        registry.issue(now, transcript(1, 2), TTL).unwrap();
        let expected = transcript(1, 2).proof_input(ProofRole::Worker);
        assert_eq!(registry.take_worker_input(now, [1; 32]), Ok(expected));
        assert_eq!(
            registry.take_worker_input(now, [1; 32]),
            Err(ChallengeError::UnknownOrConsumed)
        );
        assert_eq!(
            registry.issue(now, transcript(3, 2), TTL),
            Err(ChallengeError::ReusedIdentifier)
        );
    }

    #[test]
    fn deadline_is_exclusive_and_expiry_consumes() {
        let now = Instant::now();
        let mut registry = ChallengeRegistry::new(now);
        registry.issue(now, transcript(1, 2), TTL).unwrap();
        assert_eq!(
            registry.take_worker_input(now + TTL, [1; 32]),
            Err(ChallengeError::Expired)
        );
        assert_eq!(
            registry.take_worker_input(now + TTL, [1; 32]),
            Err(ChallengeError::UnknownOrConsumed)
        );
    }

    #[test]
    fn cancel_keeps_both_identifiers_reserved() {
        let now = Instant::now();
        let mut registry = ChallengeRegistry::new(now);
        registry.issue(now, transcript(1, 2), TTL).unwrap();
        registry.cancel(now, [1; 32]).unwrap();
        assert_eq!(
            registry.issue(now, transcript(2, 3), TTL),
            Err(ChallengeError::ReusedIdentifier)
        );
        assert_eq!(
            registry.take_worker_input(now, [1; 32]),
            Err(ChallengeError::UnknownOrConsumed)
        );
    }

    #[test]
    fn regression_and_close_are_terminal() {
        let now = Instant::now();
        let mut registry = ChallengeRegistry::new(now);
        registry.issue(now + TTL, transcript(1, 2), TTL).unwrap();
        assert_eq!(
            registry.take_worker_input(now, [1; 32]),
            Err(ChallengeError::ClockRegression)
        );
        assert_eq!(
            registry.issue(now + TTL, transcript(3, 4), TTL),
            Err(ChallengeError::Closed)
        );
    }

    #[test]
    fn invalid_lifetime_does_not_reserve_identifiers() {
        let now = Instant::now();
        let mut registry = ChallengeRegistry::new(now);
        for lifetime in [Duration::ZERO, MAX_CHALLENGE_LIFETIME + TTL] {
            assert_eq!(
                registry.issue(now, transcript(1, 2), lifetime),
                Err(ChallengeError::InvalidLifetime)
            );
        }
        registry.issue(now, transcript(1, 2), TTL).unwrap();
    }

    #[test]
    fn history_capacity_never_evicts_consumed_identifiers() {
        let now = Instant::now();
        let mut registry = ChallengeRegistry::new(now);
        let field = |index: usize| {
            let mut value = [0; AUTH_FIELD_BYTES];
            value[..8].copy_from_slice(&(index as u64).to_be_bytes());
            value
        };
        for index in 0..MAX_ISSUED_CHALLENGES {
            let session = field(index * 2 + 1);
            let challenge = field(index * 2 + 2);
            let input = HelloTranscript::new(session, challenge, [255; 32]).unwrap();
            registry.issue(now, input, TTL).unwrap();
            registry.take_worker_input(now, session).unwrap();
        }
        assert_eq!(
            registry.issue(now, transcript(1, 2), TTL),
            Err(ChallengeError::CapacityReached)
        );
        let repeated = HelloTranscript::new(field(1), field(2), [255; 32]).unwrap();
        assert_eq!(
            registry.issue(now, repeated, TTL),
            Err(ChallengeError::ReusedIdentifier)
        );
    }
}
