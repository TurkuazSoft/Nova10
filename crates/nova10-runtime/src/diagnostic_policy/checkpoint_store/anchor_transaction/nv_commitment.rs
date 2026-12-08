// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/diagnostic_policy/checkpoint_store/anchor_transaction/nv_commitment.rs
// Amac: TPM NV Extend aday protokolunun sinirli commitment dogrulamasi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Enrollment binding, exact transition ve harici digest karsilastirma
// Bagimli Oldugu Katman: Runtime | Crypto

//! Pure software qualification model for a SHA-256 NV Extend index.
//! No TPM transport, provisioning, authorization, attestation or backend.
//! The enrollment identity, baseline and observed digest must come from an
//! independently trusted, authenticated, current device/index observation.

use super::{AnchorRecordError, AnchorState, HeadAnchor, DIGEST_BYTES};
use crate::diagnostic_policy::{DiagnosticLedger, MAX_DIAGNOSTIC_TASKS};
use sha2::{Digest, Sha256};

pub mod journal;
pub mod nv_attestation;
pub mod public_area;
pub mod transport;

const EVENT_DOMAIN: &[u8] = b"NOVA10-ANCHOR-NV-EXTEND/1\0";
const MAX_TRANSITIONS: usize = 2 * MAX_DIAGNOSTIC_TASKS;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CommitmentError {
    InvalidGenesis,
    InvalidEnrollment,
    TooManyTransitions,
    Record(AnchorRecordError),
    ObservationMismatch,
}

/// Host-trusted enrollment context, not evidence of a real TPM.
/// The binding is an externally established unique enrollment identifier.
/// Do not derive it from the untrusted journal or an NV handle alone.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Enrollment {
    binding: [u8; DIGEST_BYTES],
    baseline: [u8; DIGEST_BYTES],
}

impl Enrollment {
    pub fn from_trusted_parts(
        binding: [u8; DIGEST_BYTES],
        baseline: [u8; DIGEST_BYTES],
    ) -> Result<Self, CommitmentError> {
        if binding == [0; DIGEST_BYTES] {
            return Err(CommitmentError::InvalidEnrollment);
        }
        Ok(Self { binding, baseline })
    }
}

/// The exact fixed-size event intended for NV_Extend, not a TPM command.
fn event(
    enrollment: Enrollment,
    state: AnchorState,
) -> Result<[u8; DIGEST_BYTES], CommitmentError> {
    let encoded = state.encode().map_err(CommitmentError::Record)?;
    let mut hasher = Sha256::new();
    hasher.update(EVENT_DOMAIN);
    hasher.update(enrollment.binding);
    hasher.update(encoded);
    Ok(hasher.finalize().into())
}

/// SHA-256 NV Extend arithmetic: H(previous || event).
fn extend(previous: [u8; DIGEST_BYTES], event: [u8; DIGEST_BYTES]) -> [u8; DIGEST_BYTES] {
    let mut hasher = Sha256::new();
    hasher.update(previous);
    hasher.update(event);
    hasher.finalize().into()
}

fn genesis() -> Result<AnchorState, CommitmentError> {
    let digest = super::chain_step([0; DIGEST_BYTES], 0, &DiagnosticLedger::default());
    let anchor =
        HeadAnchor::from_trusted_parts(0, digest).map_err(|_| CommitmentError::InvalidGenesis)?;
    Ok(AnchorState::Stable(anchor))
}

/// A reconstructed software cursor. It has no hardware authority.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Commitment {
    enrollment: Enrollment,
    state: AnchorState,
    digest: [u8; DIGEST_BYTES],
}

impl Commitment {
    // @dev-id NOVA10-RUNTIME-066
    // @purpose Dogrulanmis enrollment ve canonical genesis kaydini baglar.
    // @contract Expected digest only; genesis event must be committed separately.
    pub fn initial(enrollment: Enrollment) -> Result<Self, CommitmentError> {
        let state = genesis()?;
        let digest = extend(enrollment.baseline, event(enrollment, state)?);
        Ok(Self {
            enrollment,
            state,
            digest,
        })
    }

    pub fn state(&self) -> AnchorState {
        self.state
    }

    pub fn digest(&self) -> [u8; DIGEST_BYTES] {
        self.digest
    }

    // @dev-id NOVA10-RUNTIME-067
    // @purpose Yalniz siradaki exact anchor olayini ve beklenen digest'i uretir.
    // @reason Counter tek basina kayit icerigini kanitlamaz.
    // @contract No hardware operation or implicit retry.
    pub fn successor(
        self,
        next: AnchorState,
    ) -> Result<([u8; DIGEST_BYTES], Self), CommitmentError> {
        self.state
            .validate_successor(next)
            .map_err(CommitmentError::Record)?;
        let data = event(self.enrollment, next)?;
        let successor = Self {
            enrollment: self.enrollment,
            state: next,
            digest: extend(self.digest, data),
        };
        Ok((data, successor))
    }
}

// @dev-id NOVA10-RUNTIME-068
// @purpose Sinirli journal replay sonucunu harici trusted NV digest ile karsilastirir.
// @reason Eski veya alternatif journal kendi checksum'i ile kabul edilmemeli.
// @contract No automatic reset, provisioning or qualification of observed digest.
pub fn verify_history(
    enrollment: Enrollment,
    records: &[AnchorState],
    observed: [u8; DIGEST_BYTES],
) -> Result<Commitment, CommitmentError> {
    if records.len() > MAX_TRANSITIONS + 1 {
        return Err(CommitmentError::TooManyTransitions);
    }
    let (first, remaining) = records
        .split_first()
        .ok_or(CommitmentError::InvalidGenesis)?;
    let mut cursor = Commitment::initial(enrollment)?;
    if *first != cursor.state {
        return Err(CommitmentError::InvalidGenesis);
    }
    for &record in remaining {
        let (_, next) = cursor.successor(record)?;
        cursor = next;
    }
    if cursor.digest != observed {
        return Err(CommitmentError::ObservationMismatch);
    }
    Ok(cursor)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn enrollment() -> Enrollment {
        Enrollment::from_trusted_parts([1; DIGEST_BYTES], [0; DIGEST_BYTES]).unwrap()
    }

    fn history() -> ([AnchorState; 3], Commitment) {
        let initial = Commitment::initial(enrollment()).unwrap();
        let AnchorState::Stable(previous) = initial.state() else {
            panic!("expected genesis");
        };
        let next = HeadAnchor::from_trusted_parts(1, [2; DIGEST_BYTES]).unwrap();
        let pending = AnchorState::Pending { previous, next };
        let (_, intermediate) = initial.successor(pending).unwrap();
        let stable = AnchorState::Stable(next);
        let (_, tip) = intermediate.successor(stable).unwrap();
        ([initial.state(), pending, stable], tip)
    }

    #[test]
    fn exact_history_matches_external_observation() {
        let (records, tip) = history();
        assert_eq!(
            verify_history(enrollment(), &records, tip.digest()),
            Ok(tip)
        );
        assert_eq!(tip.state(), records[2]);
    }

    #[test]
    fn stale_prefix_and_alternative_content_are_rejected() {
        let (records, tip) = history();
        assert_eq!(
            verify_history(enrollment(), &records[..2], tip.digest()),
            Err(CommitmentError::ObservationMismatch)
        );
        let AnchorState::Stable(previous) = records[0] else {
            panic!("expected genesis");
        };
        let next = HeadAnchor::from_trusted_parts(1, [3; DIGEST_BYTES]).unwrap();
        let alternative = [
            records[0],
            AnchorState::Pending { previous, next },
            AnchorState::Stable(next),
        ];
        assert_eq!(
            verify_history(enrollment(), &alternative, tip.digest()),
            Err(CommitmentError::ObservationMismatch)
        );
    }

    #[test]
    fn different_enrollment_and_baseline_are_rejected() {
        let (records, tip) = history();
        for other in [
            Enrollment::from_trusted_parts([2; DIGEST_BYTES], [0; DIGEST_BYTES]).unwrap(),
            Enrollment::from_trusted_parts([1; DIGEST_BYTES], [9; DIGEST_BYTES]).unwrap(),
        ] {
            assert_eq!(
                verify_history(other, &records, tip.digest()),
                Err(CommitmentError::ObservationMismatch)
            );
        }
    }

    #[test]
    fn malformed_or_unbounded_history_is_rejected() {
        let (records, tip) = history();
        assert_eq!(
            verify_history(enrollment(), &records[1..], tip.digest()),
            Err(CommitmentError::InvalidGenesis)
        );
        assert_eq!(
            verify_history(enrollment(), &[records[0], records[2]], tip.digest()),
            Err(CommitmentError::Record(
                AnchorRecordError::InvalidTransition
            ))
        );
        let oversized = vec![records[0]; MAX_TRANSITIONS + 2];
        assert_eq!(
            verify_history(enrollment(), &oversized, tip.digest()),
            Err(CommitmentError::TooManyTransitions)
        );
    }
}
