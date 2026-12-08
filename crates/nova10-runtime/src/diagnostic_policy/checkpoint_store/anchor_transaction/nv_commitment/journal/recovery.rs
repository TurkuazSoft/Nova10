// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/diagnostic_policy/checkpoint_store/anchor_transaction/nv_commitment/journal/recovery.rs
// Amac: NV journal snapshot zinciri ve kontrollu publication
// Modul - Rust
// Version: 0.1.0
// Aciklama: Exact inventory, intent continuity ve observation kontrolu
// Bagimli Oldugu Katman: Runtime | Storage | Crypto

//! Experimental single-writer protocol in a dedicated trusted directory.
//! Expected snapshot index and NV observation must be independently trusted.
//! No TPM I/O, automatic retry, directory sync or production admission.

use super::{
    absolute, genesis, io_error, load, write_new, AnchorState, Enrollment, Journal, JournalError,
    RecoveryState, DIGEST_BYTES, MAX_RECORDS,
};
use std::{
    collections::HashSet,
    ffi::OsString,
    fs,
    path::{Path, PathBuf},
};

const MAX_SNAPSHOT: usize = 2 * (MAX_RECORDS - 1);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RecoveryError {
    Journal(JournalError),
    InvalidIndex,
    UnexpectedEntry,
    MissingSnapshot,
    InvalidContinuity,
    IntentRequired,
    IntentUnresolved,
    ReadbackMismatch,
}

impl From<JournalError> for RecoveryError {
    fn from(error: JournalError) -> Self {
        Self::Journal(error)
    }
}

fn snapshot_path(directory: &Path, index: usize) -> PathBuf {
    directory.join(format!("snapshot-{index:03}.bin"))
}

fn inventory(directory: &Path, last: usize) -> Result<(), RecoveryError> {
    absolute(directory)?;
    if last > MAX_SNAPSHOT {
        return Err(RecoveryError::InvalidIndex);
    }
    if !fs::symlink_metadata(directory).map_err(io_error)?.is_dir() {
        return Err(RecoveryError::UnexpectedEntry);
    }
    let mut expected = HashSet::<OsString>::new();
    for index in 0..=last {
        expected.insert(OsString::from(format!("snapshot-{index:03}.bin")));
    }
    for entry in fs::read_dir(directory).map_err(io_error)? {
        let entry = entry.map_err(io_error)?;
        if !expected.remove(&entry.file_name()) || !entry.file_type().map_err(io_error)?.is_file() {
            return Err(RecoveryError::UnexpectedEntry);
        }
    }
    if !expected.is_empty() {
        return Err(RecoveryError::MissingSnapshot);
    }
    Ok(())
}

fn validate_step(previous: &Journal, next: &Journal) -> Result<(), RecoveryError> {
    let linked = match previous.intent {
        None => next.intent.is_some() && previous.committed == next.committed,
        Some(intent) => {
            next.intent.is_none()
                && next.committed.len() == previous.committed.len() + 1
                && next.committed.starts_with(&previous.committed)
                && next.committed.last() == Some(&intent)
        }
    };
    if !linked {
        return Err(RecoveryError::InvalidContinuity);
    }
    Ok(())
}

fn read_chain(directory: &Path, last: usize) -> Result<Journal, RecoveryError> {
    inventory(directory, last)?;
    let mut current = load(&snapshot_path(directory, 0))?;
    if current.intent.is_some() || current.committed.len() != 1 {
        return Err(RecoveryError::InvalidContinuity);
    }
    for index in 1..=last {
        let next = load(&snapshot_path(directory, index))?;
        validate_step(&current, &next)?;
        current = next;
    }
    Ok(current)
}

fn append(directory: &Path, last: usize, next: &Journal) -> Result<usize, RecoveryError> {
    let index = last.checked_add(1).ok_or(RecoveryError::InvalidIndex)?;
    if index > MAX_SNAPSHOT {
        return Err(RecoveryError::InvalidIndex);
    }
    write_new(&snapshot_path(directory, index), next)?;
    if read_chain(directory, index)? != *next {
        return Err(RecoveryError::ReadbackMismatch);
    }
    Ok(index)
}

// @dev-id NOVA10-RUNTIME-073
// @purpose Acik enrollment sonrasi canonical genesis snapshot'i olusturur.
// @contract Existing empty trusted directory only; no implicit reset.
pub fn initialize(
    directory: &Path,
    enrollment: Enrollment,
    observed: [u8; DIGEST_BYTES],
) -> Result<(), RecoveryError> {
    absolute(directory)?;
    if !fs::symlink_metadata(directory).map_err(io_error)?.is_dir()
        || fs::read_dir(directory).map_err(io_error)?.next().is_some()
    {
        return Err(RecoveryError::UnexpectedEntry);
    }
    let state = genesis().map_err(JournalError::Commitment)?;
    let journal = Journal::new(vec![state], None)?;
    journal.inspect(enrollment, observed)?;
    write_new(&snapshot_path(directory, 0), &journal)?;
    if read_chain(directory, 0)? != journal {
        return Err(RecoveryError::ReadbackMismatch);
    }
    Ok(())
}

// @dev-id NOVA10-RUNTIME-074
// @purpose Beklenen tum snapshot'lari ve harici NV digest'i dogrular.
// @contract Caller provides independently trusted expected last snapshot index.
pub fn recover(
    directory: &Path,
    last: usize,
    enrollment: Enrollment,
    observed: [u8; DIGEST_BYTES],
) -> Result<RecoveryState, RecoveryError> {
    Ok(read_chain(directory, last)?.inspect(enrollment, observed)?)
}

// @dev-id NOVA10-RUNTIME-075
// @purpose Donanim isleminden once exact intent snapshot'i yayinlar.
// @contract No hardware command, automatic retry or durable index anchor.
pub fn prepare(
    directory: &Path,
    last: usize,
    enrollment: Enrollment,
    observed: [u8; DIGEST_BYTES],
    intended: AnchorState,
) -> Result<usize, RecoveryError> {
    let current = read_chain(directory, last)?;
    if current.intent.is_some() {
        return Err(RecoveryError::IntentUnresolved);
    }
    current.inspect(enrollment, observed)?;
    let next = Journal::new(current.committed, Some(intended))?;
    append(directory, last, &next)
}

// @dev-id NOVA10-RUNTIME-076
// @purpose Yalniz exact intent digest'i goruldugunde yeni committed snapshot yazar.
// @contract Previous digest or unknown observation never authorizes finalization.
pub fn finalize(
    directory: &Path,
    last: usize,
    enrollment: Enrollment,
    observed: [u8; DIGEST_BYTES],
) -> Result<usize, RecoveryError> {
    let mut current = read_chain(directory, last)?;
    let intent = current.intent.ok_or(RecoveryError::IntentRequired)?;
    if !matches!(
        current.inspect(enrollment, observed)?,
        RecoveryState::IntentObserved(_)
    ) {
        return Err(RecoveryError::IntentUnresolved);
    }
    current.committed.push(intent);
    let next = Journal::new(current.committed, None)?;
    append(directory, last, &next)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::diagnostic_policy::checkpoint_store::{
        anchor_transaction::nv_commitment::Commitment, HeadAnchor,
    };

    struct TestDir(PathBuf);

    impl TestDir {
        fn create() -> Self {
            let mut random = [0; 16];
            getrandom::fill(&mut random).unwrap();
            let name = format!("nova10-nv-recovery-{:032x}", u128::from_be_bytes(random));
            let path = std::env::temp_dir().join(name);
            fs::create_dir(&path).unwrap();
            Self(path)
        }
    }

    impl Drop for TestDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    fn fixture() -> (TestDir, Enrollment, Commitment, AnchorState, Commitment) {
        let dir = TestDir::create();
        let enrollment =
            Enrollment::from_trusted_parts([1; DIGEST_BYTES], [0; DIGEST_BYTES]).unwrap();
        let initial = Commitment::initial(enrollment).unwrap();
        initialize(&dir.0, enrollment, initial.digest()).unwrap();
        let AnchorState::Stable(previous) = initial.state() else {
            panic!("expected genesis");
        };
        let next = HeadAnchor::from_trusted_parts(1, [2; DIGEST_BYTES]).unwrap();
        let intent = AnchorState::Pending { previous, next };
        let (_, advanced) = initial.successor(intent).unwrap();
        (dir, enrollment, initial, intent, advanced)
    }

    #[test]
    fn publication_requires_exact_observed_intent() {
        let (dir, enrollment, initial, intent, advanced) = fixture();
        let last = prepare(&dir.0, 0, enrollment, initial.digest(), intent).unwrap();
        assert_eq!(last, 1);
        assert_eq!(
            recover(&dir.0, last, enrollment, initial.digest()),
            Ok(RecoveryState::IntentNotObserved)
        );
        assert_eq!(
            finalize(&dir.0, last, enrollment, initial.digest()),
            Err(RecoveryError::IntentUnresolved)
        );
        assert_eq!(
            prepare(&dir.0, last, enrollment, initial.digest(), intent),
            Err(RecoveryError::IntentUnresolved)
        );
        let last = finalize(&dir.0, last, enrollment, advanced.digest()).unwrap();
        assert_eq!(last, 2);
        assert_eq!(
            recover(&dir.0, last, enrollment, advanced.digest()),
            Ok(RecoveryState::Clean(advanced))
        );
        assert!(snapshot_path(&dir.0, 1).exists());
    }

    #[test]
    fn missing_or_unexpected_snapshot_never_falls_back() {
        let (dir, enrollment, initial, intent, _) = fixture();
        prepare(&dir.0, 0, enrollment, initial.digest(), intent).unwrap();
        assert_eq!(
            recover(&dir.0, 0, enrollment, initial.digest()),
            Err(RecoveryError::UnexpectedEntry)
        );
        fs::remove_file(snapshot_path(&dir.0, 1)).unwrap();
        assert_eq!(
            recover(&dir.0, 1, enrollment, initial.digest()),
            Err(RecoveryError::MissingSnapshot)
        );
    }

    #[test]
    fn valid_individual_snapshot_cannot_skip_intent() {
        let (dir, enrollment, initial, intent, advanced) = fixture();
        let skipped = Journal::new(vec![initial.state(), intent], None).unwrap();
        write_new(&snapshot_path(&dir.0, 1), &skipped).unwrap();
        assert_eq!(
            recover(&dir.0, 1, enrollment, advanced.digest()),
            Err(RecoveryError::InvalidContinuity)
        );
    }
}
