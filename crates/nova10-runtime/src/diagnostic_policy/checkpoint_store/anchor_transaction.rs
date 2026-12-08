// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/diagnostic_policy/checkpoint_store/anchor_transaction.rs
// Amac: Harici anchor kaydi ve iki asamali checkpoint koordinasyonu
// Modul - Rust
// Version: 0.1.0
// Aciklama: Compare-and-set, pending intent ve fail-closed recovery
// Bagimli Oldugu Katman: Runtime | Storage

//! Experimental host-local protocol. No qualified anchor backend exists.
//! A backend must independently provide durable, atomic compare-and-set,
//! freshness and rollback resistance. Ordinary files are not such a backend.
//! All operations require a single trusted writer; no execution authority.

use super::{
    chain_step, publish_anchored_generation, recover_anchored_chain, recover_pending_chain,
    verify_successor, CheckpointStoreError, DiagnosticLedger, HeadAnchor, DIGEST_BYTES,
};
use std::path::Path;

pub mod nv_commitment;
pub mod task_session;

const RECORD_HEADER: &[u8] = b"NOVA10-ANCHOR/1\n";
const ANCHOR_BYTES: usize = 8 + DIGEST_BYTES;
const STABLE_TAG: u8 = 0;
const PENDING_TAG: u8 = 1;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AnchorState {
    Stable(HeadAnchor),
    Pending {
        previous: HeadAnchor,
        next: HeadAnchor,
    },
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AnchorRecordError {
    InvalidFormat,
    InvalidGeneration,
    InvalidTransition,
    RevisionMismatch,
}

impl AnchorState {
    fn validate(self) -> Result<(), AnchorRecordError> {
        if let Self::Pending { previous, next } = self {
            if previous.generation().checked_add(1) != Some(next.generation()) {
                return Err(AnchorRecordError::InvalidTransition);
            }
        }
        Ok(())
    }

    // @dev-id NOVA10-RUNTIME-064
    // @purpose Stable ve Pending durumlarini tek monoton mantiksal revizyona baglar.
    // @contract Logical revision only; hardware counter enrollment is separate.
    pub fn revision(self) -> Result<u64, AnchorRecordError> {
        self.validate()?;
        Ok(match self {
            Self::Stable(anchor) => 2 * anchor.generation() as u64,
            Self::Pending { previous, .. } => 2 * previous.generation() as u64 + 1,
        })
    }

    /// The caller must obtain this revision independently from a qualified
    /// freshness source. A revision stored alongside this record is not proof.
    pub fn verify_revision(self, observed: u64) -> Result<(), AnchorRecordError> {
        if self.revision()? != observed {
            return Err(AnchorRecordError::RevisionMismatch);
        }
        Ok(())
    }

    // @dev-id NOVA10-RUNTIME-065
    // @purpose Yalniz exact Stable -> Pending -> Stable ilerlemesini kabul eder.
    // @reason CAS tek basina geri alma veya farkli intent'i engellemez.
    // @contract Provider must enforce this before durable mutation as well.
    pub fn validate_successor(self, replacement: Self) -> Result<(), AnchorRecordError> {
        self.validate()?;
        replacement.validate()?;
        let linked = match (self, replacement) {
            (Self::Stable(current), Self::Pending { previous, .. }) => current == previous,
            (Self::Pending { next, .. }, Self::Stable(current)) => next == current,
            _ => false,
        };
        if !linked || self.revision()?.checked_add(1) != Some(replacement.revision()?) {
            return Err(AnchorRecordError::InvalidTransition);
        }
        Ok(())
    }

    /// Versioned bounded representation, not authenticated or rollback safe.
    pub fn encode(self) -> Result<Vec<u8>, AnchorRecordError> {
        self.validate()?;
        let mut bytes = RECORD_HEADER.to_vec();
        match self {
            Self::Stable(anchor) => {
                bytes.push(STABLE_TAG);
                append_anchor(&mut bytes, anchor);
            }
            Self::Pending { previous, next } => {
                bytes.push(PENDING_TAG);
                append_anchor(&mut bytes, previous);
                append_anchor(&mut bytes, next);
            }
        }
        Ok(bytes)
    }

    pub fn decode(bytes: &[u8]) -> Result<Self, AnchorRecordError> {
        let body = bytes
            .strip_prefix(RECORD_HEADER)
            .ok_or(AnchorRecordError::InvalidFormat)?;
        let state = match body.split_first() {
            Some((&STABLE_TAG, record)) => Self::Stable(decode_anchor(record)?),
            Some((&PENDING_TAG, records)) if records.len() == 2 * ANCHOR_BYTES => Self::Pending {
                previous: decode_anchor(&records[..ANCHOR_BYTES])?,
                next: decode_anchor(&records[ANCHOR_BYTES..])?,
            },
            _ => return Err(AnchorRecordError::InvalidFormat),
        };
        state.validate()?;
        Ok(state)
    }
}

fn append_anchor(bytes: &mut Vec<u8>, anchor: HeadAnchor) {
    bytes.extend_from_slice(&(anchor.generation() as u64).to_be_bytes());
    bytes.extend_from_slice(&anchor.digest());
}

fn decode_anchor(bytes: &[u8]) -> Result<HeadAnchor, AnchorRecordError> {
    if bytes.len() != ANCHOR_BYTES {
        return Err(AnchorRecordError::InvalidFormat);
    }
    let generation = u64::from_be_bytes(bytes[..8].try_into().expect("fixed size"));
    let generation =
        usize::try_from(generation).map_err(|_| AnchorRecordError::InvalidGeneration)?;
    let digest = bytes[8..].try_into().expect("fixed size");
    HeadAnchor::from_trusted_parts(generation, digest)
        .map_err(|_| AnchorRecordError::InvalidGeneration)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BackendError {
    Unavailable,
    Conflict,
    Uncertain,
}

/// Trusted host adapter contract only. No production implementation.
/// A successful CAS must durably store the exact replacement atomically.
/// Missing, corrupt or stale state must be an error, not an empty state.
/// An uncertain write must never be reported as a conflict or success.
/// Implementations must enforce exact successor transitions and independently
/// verify freshness; the logical revision is not itself a trusted counter.
pub trait AnchorBackend {
    fn read(&mut self) -> Result<AnchorState, BackendError>;

    fn compare_and_set(
        &mut self,
        expected: AnchorState,
        replacement: AnchorState,
    ) -> Result<(), BackendError>;
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TransactionError {
    Backend(BackendError),
    Record(AnchorRecordError),
    Checkpoint(CheckpointStoreError),
    PendingRecovery,
    ReadbackMismatch,
}

fn checked_read(backend: &mut impl AnchorBackend) -> Result<AnchorState, TransactionError> {
    let state = backend.read().map_err(TransactionError::Backend)?;
    state.validate().map_err(TransactionError::Record)?;
    Ok(state)
}

fn transition(
    backend: &mut impl AnchorBackend,
    expected: AnchorState,
    replacement: AnchorState,
) -> Result<(), TransactionError> {
    expected
        .validate_successor(replacement)
        .map_err(TransactionError::Record)?;
    backend
        .compare_and_set(expected, replacement)
        .map_err(TransactionError::Backend)?;
    if checked_read(backend)? != replacement {
        return Err(TransactionError::ReadbackMismatch);
    }
    Ok(())
}

// @dev-id NOVA10-RUNTIME-059
// @purpose Checkpoint oncesinde exact successor intent kaydini dogrular.
// @reason Anchor update belirsizse disk publication veya task ilerlememeli.
// @contract Experimental backend contract; no real side-effect admission.
pub fn publish(
    directory: &Path,
    backend: &mut impl AnchorBackend,
    ledger: &DiagnosticLedger,
) -> Result<HeadAnchor, TransactionError> {
    let AnchorState::Stable(previous) = checked_read(backend)? else {
        return Err(TransactionError::PendingRecovery);
    };
    let current =
        recover_anchored_chain(directory, previous).map_err(TransactionError::Checkpoint)?;
    verify_successor(&current, ledger).map_err(TransactionError::Checkpoint)?;
    let generation = previous.generation() + 1;
    let digest = chain_step(previous.digest(), generation, ledger);
    let next =
        HeadAnchor::from_trusted_parts(generation, digest).map_err(TransactionError::Checkpoint)?;
    let pending = AnchorState::Pending { previous, next };
    transition(backend, AnchorState::Stable(previous), pending)?;
    let published = publish_anchored_generation(directory, previous, ledger)
        .map_err(TransactionError::Checkpoint)?;
    if published != next {
        return Err(TransactionError::ReadbackMismatch);
    }
    transition(backend, pending, AnchorState::Stable(next))?;
    Ok(next)
}

// @dev-id NOVA10-RUNTIME-060
// @purpose Pending intent yalniz exact yeni zincir mevcutsa finalize edilir.
// @reason Eski zincire otomatik donus veya yeni anchor uydurma engellenmeli.
// @contract Missing or partial publication requires explicit reconciliation.
pub fn recover(
    directory: &Path,
    backend: &mut impl AnchorBackend,
) -> Result<DiagnosticLedger, TransactionError> {
    let state = checked_read(backend)?;
    match state {
        AnchorState::Stable(anchor) => {
            recover_anchored_chain(directory, anchor).map_err(TransactionError::Checkpoint)
        }
        AnchorState::Pending { previous, next } => {
            let ledger = recover_pending_chain(directory, previous, next)
                .map_err(TransactionError::Checkpoint)?;
            transition(backend, state, AnchorState::Stable(next))?;
            Ok(ledger)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::diagnostic_policy::{DiagnosticProposal, DiagnosticStatus};
    use nova10_ipc::encode_frame;
    use std::{fs, path::PathBuf};

    struct TestDirectory(PathBuf);

    impl TestDirectory {
        fn create() -> Self {
            let mut random = [0; 16];
            getrandom::fill(&mut random).unwrap();
            let name = format!("nova10-anchor-{:032x}", u128::from_be_bytes(random));
            let path = std::env::temp_dir().join(name);
            fs::create_dir(&path).unwrap();
            Self(path)
        }
    }

    impl Drop for TestDirectory {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    struct TestBackend {
        state: AnchorState,
        fail_on_stable: bool,
        fail_on_pending: bool,
    }

    impl AnchorBackend for TestBackend {
        fn read(&mut self) -> Result<AnchorState, BackendError> {
            Ok(self.state)
        }

        fn compare_and_set(
            &mut self,
            expected: AnchorState,
            replacement: AnchorState,
        ) -> Result<(), BackendError> {
            if self.state != expected {
                return Err(BackendError::Conflict);
            }
            if matches!(replacement, AnchorState::Stable(_)) && self.fail_on_stable {
                return Err(BackendError::Uncertain);
            }
            if matches!(replacement, AnchorState::Pending { .. }) && self.fail_on_pending {
                return Err(BackendError::Uncertain);
            }
            self.state = replacement;
            Ok(())
        }
    }

    fn fixture() -> (TestDirectory, TestBackend, DiagnosticLedger) {
        let dir = TestDirectory::create();
        let genesis = super::super::initialize_anchored_chain(&dir.0).unwrap();
        let backend = TestBackend {
            state: AnchorState::Stable(genesis),
            fail_on_stable: false,
            fail_on_pending: false,
        };
        let mut ledger = DiagnosticLedger::default();
        let frame = encode_frame("1\nREQUEST\ntask-a\nCOUNT_UTF8_BYTES\nabc").unwrap();
        let proposal = DiagnosticProposal::parse(&frame).unwrap();
        ledger.submit(proposal).unwrap();
        (dir, backend, ledger)
    }

    #[test]
    fn record_codec_is_exact_and_rejects_invalid_transition() {
        let previous = HeadAnchor::from_trusted_parts(0, [1; DIGEST_BYTES]).unwrap();
        let next = HeadAnchor::from_trusted_parts(1, [2; DIGEST_BYTES]).unwrap();
        for state in [
            AnchorState::Stable(previous),
            AnchorState::Pending { previous, next },
        ] {
            let bytes = state.encode().unwrap();
            assert_eq!(AnchorState::decode(&bytes), Ok(state));
            assert!(AnchorState::decode(&bytes[..bytes.len() - 1]).is_err());
            let mut extra = bytes;
            extra.push(0);
            assert!(AnchorState::decode(&extra).is_err());
        }
        let invalid = AnchorState::Pending {
            previous: next,
            next: previous,
        };
        assert_eq!(invalid.encode(), Err(AnchorRecordError::InvalidTransition));
    }

    #[test]
    fn transaction_publishes_and_recovers_terminal_ids() {
        let (dir, mut backend, ledger) = fixture();
        let anchor = publish(&dir.0, &mut backend, &ledger).unwrap();
        assert_eq!(backend.state, AnchorState::Stable(anchor));
        let restored = recover(&dir.0, &mut backend).unwrap();
        let id = nova10_core::RequestId::parse("task-a").unwrap();
        assert_eq!(restored.status(&id), Some(DiagnosticStatus::Recovered));
    }

    #[test]
    fn uncertain_intent_prevents_disk_publication() {
        let (dir, mut backend, ledger) = fixture();
        backend.fail_on_pending = true;
        assert_eq!(
            publish(&dir.0, &mut backend, &ledger),
            Err(TransactionError::Backend(BackendError::Uncertain))
        );
        assert!(!dir.0.join("generation-001.bin").exists());
    }

    #[test]
    fn uncertain_finalization_recovers_only_exact_pending_successor() {
        let (dir, mut backend, ledger) = fixture();
        backend.fail_on_stable = true;
        assert_eq!(
            publish(&dir.0, &mut backend, &ledger),
            Err(TransactionError::Backend(BackendError::Uncertain))
        );
        let AnchorState::Pending { next, .. } = backend.state else {
            panic!("pending intent lost");
        };
        assert_eq!(
            publish(&dir.0, &mut backend, &ledger),
            Err(TransactionError::PendingRecovery)
        );
        backend.fail_on_stable = false;
        assert_eq!(recover(&dir.0, &mut backend).unwrap().len(), 1);
        assert_eq!(backend.state, AnchorState::Stable(next));
    }

    #[test]
    fn pending_without_publication_never_falls_back() {
        let (dir, mut backend, ledger) = fixture();
        let AnchorState::Stable(previous) = backend.state else {
            panic!("expected genesis");
        };
        let digest = chain_step(previous.digest(), 1, &ledger);
        let next = HeadAnchor::from_trusted_parts(1, digest).unwrap();
        let pending = AnchorState::Pending { previous, next };
        backend.state = pending;
        assert!(matches!(
            recover(&dir.0, &mut backend),
            Err(TransactionError::Checkpoint(
                CheckpointStoreError::MissingGeneration
            ))
        ));
        assert_eq!(backend.state, pending);
    }

    #[test]
    fn pending_recovery_rejects_inconsistent_previous_anchor() {
        let (dir, mut backend, ledger) = fixture();
        backend.fail_on_stable = true;
        assert_eq!(
            publish(&dir.0, &mut backend, &ledger),
            Err(TransactionError::Backend(BackendError::Uncertain))
        );
        let AnchorState::Pending { previous, next } = backend.state else {
            panic!("pending intent lost");
        };
        let mut digest = previous.digest();
        digest[0] ^= 1;
        let wrong = HeadAnchor::from_trusted_parts(previous.generation(), digest).unwrap();
        let inconsistent = AnchorState::Pending {
            previous: wrong,
            next,
        };
        backend.state = inconsistent;
        backend.fail_on_stable = false;
        assert!(recover_anchored_chain(&dir.0, next).is_ok());
        assert!(matches!(
            recover(&dir.0, &mut backend),
            Err(TransactionError::Checkpoint(
                CheckpointStoreError::AnchorMismatch
            ))
        ));
        assert_eq!(backend.state, inconsistent);
    }

    #[test]
    fn persisted_intent_with_lost_acknowledgement_stays_pending() {
        struct LostAckBackend(AnchorState);

        impl AnchorBackend for LostAckBackend {
            fn read(&mut self) -> Result<AnchorState, BackendError> {
                Ok(self.0)
            }

            fn compare_and_set(
                &mut self,
                expected: AnchorState,
                replacement: AnchorState,
            ) -> Result<(), BackendError> {
                if self.0 != expected {
                    return Err(BackendError::Conflict);
                }
                self.0 = replacement;
                Err(BackendError::Uncertain)
            }
        }

        let (dir, backend, ledger) = fixture();
        let mut backend = LostAckBackend(backend.state);
        assert_eq!(
            publish(&dir.0, &mut backend, &ledger),
            Err(TransactionError::Backend(BackendError::Uncertain))
        );
        assert!(matches!(backend.0, AnchorState::Pending { .. }));
        assert!(!dir.0.join("generation-001.bin").exists());
        assert_eq!(
            publish(&dir.0, &mut backend, &ledger),
            Err(TransactionError::PendingRecovery)
        );
        assert!(matches!(
            recover(&dir.0, &mut backend),
            Err(TransactionError::Checkpoint(
                CheckpointStoreError::MissingGeneration
            ))
        ));
    }

    #[test]
    fn session_requires_publication_and_never_restores_live_approval() {
        use task_session::{DiagnosticSession, SessionError};
        let (dir, backend, _) = fixture();
        let genesis = backend.state;
        let frame = encode_frame("1\nREQUEST\ntask-a\nCOUNT_UTF8_BYTES\nabc").unwrap();
        let mut session = DiagnosticSession::open(dir.0.clone(), backend).unwrap();
        let id = session
            .submit(DiagnosticProposal::parse(&frame).unwrap())
            .unwrap();
        assert!(dir.0.join("generation-001.bin").exists());
        assert_eq!(session.status(&id), Some(DiagnosticStatus::Proposed));
        let now = std::time::Instant::now();
        session.approve(&id, now).unwrap();
        assert_eq!(session.evaluate(&id, now, &frame).unwrap().utf8_bytes, 3);
        drop(session);

        let AnchorState::Stable(previous) = genesis else {
            panic!("expected genesis");
        };
        let mut ledger = DiagnosticLedger::default();
        ledger
            .submit(DiagnosticProposal::parse(&frame).unwrap())
            .unwrap();
        let next =
            HeadAnchor::from_trusted_parts(1, chain_step(previous.digest(), 1, &ledger)).unwrap();
        let backend = TestBackend {
            state: AnchorState::Stable(next),
            fail_on_stable: false,
            fail_on_pending: false,
        };
        let mut restored = DiagnosticSession::open(dir.0.clone(), backend).unwrap();
        assert_eq!(restored.status(&id), Some(DiagnosticStatus::Recovered));
        assert!(matches!(
            restored.submit(DiagnosticProposal::parse(&frame).unwrap()),
            Err(SessionError::Ledger(
                crate::diagnostic_policy::DiagnosticLedgerError::DuplicateRequest
            ))
        ));
        assert!(restored.approve(&id, now).is_err());
    }

    #[test]
    fn uncertain_publication_closes_session_before_any_approval() {
        use task_session::{DiagnosticSession, SessionError};
        let (dir, mut backend, _) = fixture();
        backend.fail_on_stable = true;
        let mut session = DiagnosticSession::open(dir.0.clone(), backend).unwrap();
        let frame = encode_frame("1\nREQUEST\ntask-a\nCOUNT_UTF8_BYTES\nabc").unwrap();
        let id = nova10_core::RequestId::parse("task-a").unwrap();
        assert!(matches!(
            session.submit(DiagnosticProposal::parse(&frame).unwrap()),
            Err(SessionError::Transaction(TransactionError::Backend(
                BackendError::Uncertain
            )))
        ));
        assert!(session.is_closed());
        assert!(session.pending_proposal(&id).is_none());
        assert_eq!(
            session.approve(&id, std::time::Instant::now()),
            Err(SessionError::Closed)
        );
        assert_eq!(
            session.evaluate(&id, std::time::Instant::now(), &frame),
            Err(SessionError::Closed)
        );
    }

    #[test]
    fn session_closes_if_checkpoint_disappears_after_approval() {
        use task_session::{DiagnosticSession, SessionError};
        let (dir, backend, _) = fixture();
        let mut session = DiagnosticSession::open(dir.0.clone(), backend).unwrap();
        let frame = encode_frame("1\nREQUEST\ntask-a\nCOUNT_UTF8_BYTES\nabc").unwrap();
        let id = session
            .submit(DiagnosticProposal::parse(&frame).unwrap())
            .unwrap();
        let now = std::time::Instant::now();
        session.approve(&id, now).unwrap();
        fs::remove_file(dir.0.join("generation-001.bin")).unwrap();
        assert!(matches!(
            session.evaluate(&id, now, &frame),
            Err(SessionError::Transaction(TransactionError::Checkpoint(
                CheckpointStoreError::MissingGeneration
            )))
        ));
        assert!(session.is_closed());
    }

    #[test]
    fn anchor_revisions_distinguish_pending_and_stable_states() {
        let genesis = HeadAnchor::from_trusted_parts(0, [1; DIGEST_BYTES]).unwrap();
        let first = HeadAnchor::from_trusted_parts(1, [2; DIGEST_BYTES]).unwrap();
        let stable = AnchorState::Stable(genesis);
        let pending = AnchorState::Pending {
            previous: genesis,
            next: first,
        };
        let completed = AnchorState::Stable(first);
        for (revision, state) in [stable, pending, completed].into_iter().enumerate() {
            assert_eq!(state.revision(), Ok(revision as u64));
            assert_eq!(state.verify_revision(revision as u64), Ok(()));
            assert_eq!(
                state.verify_revision(revision as u64 + 1),
                Err(AnchorRecordError::RevisionMismatch)
            );
        }
        assert_eq!(stable.validate_successor(pending), Ok(()));
        assert_eq!(pending.validate_successor(completed), Ok(()));
    }

    #[test]
    fn anchor_transition_rejects_skips_rollback_and_wrong_digest() {
        let genesis = HeadAnchor::from_trusted_parts(0, [1; DIGEST_BYTES]).unwrap();
        let first = HeadAnchor::from_trusted_parts(1, [2; DIGEST_BYTES]).unwrap();
        let wrong = HeadAnchor::from_trusted_parts(1, [3; DIGEST_BYTES]).unwrap();
        let stable = AnchorState::Stable(genesis);
        let pending = AnchorState::Pending {
            previous: genesis,
            next: first,
        };
        let completed = AnchorState::Stable(first);
        for (before, after) in [
            (stable, completed),
            (pending, stable),
            (completed, pending),
            (stable, stable),
            (pending, AnchorState::Stable(wrong)),
            (pending, pending),
        ] {
            assert_eq!(
                before.validate_successor(after),
                Err(AnchorRecordError::InvalidTransition)
            );
        }
        assert_eq!(
            stable.verify_revision(completed.revision().unwrap()),
            Err(AnchorRecordError::RevisionMismatch)
        );
    }
}
