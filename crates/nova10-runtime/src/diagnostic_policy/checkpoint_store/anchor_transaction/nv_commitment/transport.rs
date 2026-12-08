// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/diagnostic_policy/checkpoint_store/anchor_transaction/nv_commitment/transport.rs
// Amac: NV transport ve journal yazma koordinasyonu
// Modul - Rust
// Version: 0.1.0
// Aciklama: Fresh observation, exact intent, single attempt ve readback
// Bagimli Oldugu Katman: Runtime | Storage | Crypto

//! Experimental adapter contracts and single-attempt coordinator.
//! No real TPM transport or independently durable index implementation.
//! All providers must share exclusive writer custody for the whole operation.

use super::{
    journal::{recovery, RecoveryState},
    AnchorState, Commitment, CommitmentError, Enrollment, DIGEST_BYTES,
};
use std::path::Path;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TransportError {
    Unavailable,
    AuthenticationFailed,
    Uncertain,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Observation {
    pub binding: [u8; DIGEST_BYTES],
    pub digest: [u8; DIGEST_BYTES],
}

/// Host-trusted adapter contract, not an authenticated channel itself.
/// Every read must be fresh and authenticated for the enrolled device/index.
/// Extend must check the same identity and expected digest under exclusive
/// custody and submit exactly one event, without implicit transport retries.
pub trait NvTransport {
    fn read_current(&mut self, enrollment: Enrollment) -> Result<Observation, TransportError>;

    fn extend_once(
        &mut self,
        enrollment: Enrollment,
        expected: [u8; DIGEST_BYTES],
        event: [u8; DIGEST_BYTES],
    ) -> Result<(), TransportError>;
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum IndexError {
    Unavailable,
    Conflict,
    Uncertain,
}

/// Independently trusted durable snapshot index, never derived from inventory.
/// CAS success requires atomic, rollback-resistant persistence of the exact
/// successor. A failed or uncertain CAS requires explicit reconciliation.
pub trait SnapshotIndex {
    fn current(&mut self) -> Result<usize, IndexError>;
    fn compare_and_set(&mut self, expected: usize, next: usize) -> Result<(), IndexError>;
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CoordinatorError {
    Transport(TransportError),
    Index(IndexError),
    Recovery(recovery::RecoveryError),
    Commitment(CommitmentError),
    WrongEnrollment,
    UnresolvedIntent,
    ObservationMismatch,
    IndexMismatch,
}

fn observe(
    transport: &mut impl NvTransport,
    enrollment: Enrollment,
) -> Result<[u8; DIGEST_BYTES], CoordinatorError> {
    let current = transport
        .read_current(enrollment)
        .map_err(CoordinatorError::Transport)?;
    if current.binding != enrollment.binding {
        return Err(CoordinatorError::WrongEnrollment);
    }
    Ok(current.digest)
}

fn advance_index(
    index: &mut impl SnapshotIndex,
    previous: usize,
    next: usize,
) -> Result<(), CoordinatorError> {
    if previous.checked_add(1) != Some(next) {
        return Err(CoordinatorError::IndexMismatch);
    }
    index
        .compare_and_set(previous, next)
        .map_err(CoordinatorError::Index)?;
    if index.current().map_err(CoordinatorError::Index)? != next {
        return Err(CoordinatorError::IndexMismatch);
    }
    Ok(())
}

// @dev-id NOVA10-RUNTIME-077
// @purpose Harici index ve fresh NV observation ile recovery siniflandirmasi.
// @contract Read-only; no retry, finalization or execution authority.
pub fn inspect(
    directory: &Path,
    enrollment: Enrollment,
    transport: &mut impl NvTransport,
    index: &mut impl SnapshotIndex,
) -> Result<RecoveryState, CoordinatorError> {
    let last = index.current().map_err(CoordinatorError::Index)?;
    let digest = observe(transport, enrollment)?;
    recovery::recover(directory, last, enrollment, digest).map_err(CoordinatorError::Recovery)
}

// @dev-id NOVA10-RUNTIME-078
// @purpose Intent ve trusted index dogrulanmadan NV write yapilmasini engeller.
// @reason Belirsiz extend veya CAS islemi otomatik tekrar edilmemeli.
// @contract Any error stops the operation; explicit reconciliation is required.
// No real adapter is qualified. Clean journal does not grant execution.
pub fn advance(
    directory: &Path,
    enrollment: Enrollment,
    transport: &mut impl NvTransport,
    index: &mut impl SnapshotIndex,
    intended: AnchorState,
) -> Result<Commitment, CoordinatorError> {
    let last = index.current().map_err(CoordinatorError::Index)?;
    let observed = observe(transport, enrollment)?;
    let state = recovery::recover(directory, last, enrollment, observed)
        .map_err(CoordinatorError::Recovery)?;
    let RecoveryState::Clean(current) = state else {
        return Err(CoordinatorError::UnresolvedIntent);
    };
    let (event, expected) = current
        .successor(intended)
        .map_err(CoordinatorError::Commitment)?;
    let prepared = recovery::prepare(directory, last, enrollment, observed, intended)
        .map_err(CoordinatorError::Recovery)?;
    advance_index(index, last, prepared)?;
    if observe(transport, enrollment)? != current.digest() {
        return Err(CoordinatorError::ObservationMismatch);
    }
    transport
        .extend_once(enrollment, current.digest(), event)
        .map_err(CoordinatorError::Transport)?;
    let observed = observe(transport, enrollment)?;
    if observed != expected.digest() {
        return Err(CoordinatorError::ObservationMismatch);
    }
    let committed = recovery::finalize(directory, prepared, enrollment, observed)
        .map_err(CoordinatorError::Recovery)?;
    advance_index(index, prepared, committed)?;
    if inspect(directory, enrollment, transport, index)? != RecoveryState::Clean(expected) {
        return Err(CoordinatorError::ObservationMismatch);
    }
    Ok(expected)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::diagnostic_policy::checkpoint_store::HeadAnchor;
    use std::{fs, path::PathBuf};

    struct TestDir(PathBuf);

    impl Drop for TestDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    struct Device {
        observation: Observation,
        writes: usize,
        lose_ack: bool,
    }

    impl NvTransport for Device {
        fn read_current(&mut self, _: Enrollment) -> Result<Observation, TransportError> {
            Ok(self.observation)
        }

        fn extend_once(
            &mut self,
            enrollment: Enrollment,
            expected: [u8; DIGEST_BYTES],
            event: [u8; DIGEST_BYTES],
        ) -> Result<(), TransportError> {
            if self.observation.binding != enrollment.binding
                || self.observation.digest != expected
            {
                return Err(TransportError::AuthenticationFailed);
            }
            self.writes += 1;
            self.observation.digest = super::super::extend(expected, event);
            if self.lose_ack {
                return Err(TransportError::Uncertain);
            }
            Ok(())
        }
    }

    struct Index {
        last: usize,
        fail: bool,
    }

    impl SnapshotIndex for Index {
        fn current(&mut self) -> Result<usize, IndexError> {
            Ok(self.last)
        }

        fn compare_and_set(&mut self, expected: usize, next: usize) -> Result<(), IndexError> {
            if self.fail {
                return Err(IndexError::Uncertain);
            }
            if self.last != expected {
                return Err(IndexError::Conflict);
            }
            self.last = next;
            Ok(())
        }
    }

    fn fixture() -> (TestDir, Enrollment, Device, Index, AnchorState, Commitment) {
        let mut random = [0; 16];
        getrandom::fill(&mut random).unwrap();
        let name = format!("nova10-nv-transport-{:032x}", u128::from_be_bytes(random));
        let dir = TestDir(std::env::temp_dir().join(name));
        fs::create_dir(&dir.0).unwrap();
        let enrollment =
            Enrollment::from_trusted_parts([1; DIGEST_BYTES], [0; DIGEST_BYTES]).unwrap();
        let initial = Commitment::initial(enrollment).unwrap();
        recovery::initialize(&dir.0, enrollment, initial.digest()).unwrap();
        let AnchorState::Stable(previous) = initial.state() else {
            panic!("expected genesis");
        };
        let next = HeadAnchor::from_trusted_parts(1, [2; DIGEST_BYTES]).unwrap();
        let intended = AnchorState::Pending { previous, next };
        let (_, advanced) = initial.successor(intended).unwrap();
        let device = Device {
            observation: Observation {
                binding: enrollment.binding,
                digest: initial.digest(),
            },
            writes: 0,
            lose_ack: false,
        };
        let index = Index {
            last: 0,
            fail: false,
        };
        (dir, enrollment, device, index, intended, advanced)
    }

    #[test]
    fn exact_intent_is_extended_once_and_committed() {
        let (dir, enrollment, mut device, mut index, intended, advanced) = fixture();
        assert_eq!(
            advance(&dir.0, enrollment, &mut device, &mut index, intended),
            Ok(advanced)
        );
        assert_eq!(device.writes, 1);
        assert_eq!(index.last, 2);
        assert_eq!(
            inspect(&dir.0, enrollment, &mut device, &mut index),
            Ok(RecoveryState::Clean(advanced))
        );
    }

    #[test]
    fn lost_acknowledgement_does_not_repeat_extend() {
        let (dir, enrollment, mut device, mut index, intended, advanced) = fixture();
        device.lose_ack = true;
        assert_eq!(
            advance(&dir.0, enrollment, &mut device, &mut index, intended),
            Err(CoordinatorError::Transport(TransportError::Uncertain))
        );
        assert_eq!(
            inspect(&dir.0, enrollment, &mut device, &mut index),
            Ok(RecoveryState::IntentObserved(advanced))
        );
        assert_eq!(
            advance(&dir.0, enrollment, &mut device, &mut index, intended),
            Err(CoordinatorError::UnresolvedIntent)
        );
        assert_eq!(device.writes, 1);
        assert_eq!(index.last, 1);
    }

    #[test]
    fn uncertain_index_and_wrong_enrollment_prevent_write() {
        let (dir, enrollment, mut device, mut index, intended, _) = fixture();
        device.observation.binding = [9; DIGEST_BYTES];
        assert_eq!(
            advance(&dir.0, enrollment, &mut device, &mut index, intended),
            Err(CoordinatorError::WrongEnrollment)
        );
        device.observation.binding = enrollment.binding;
        index.fail = true;
        assert_eq!(
            advance(&dir.0, enrollment, &mut device, &mut index, intended),
            Err(CoordinatorError::Index(IndexError::Uncertain))
        );
        assert_eq!(device.writes, 0);
        assert_eq!(index.last, 0);
        assert!(dir.0.join("snapshot-001.bin").exists());
    }
}
