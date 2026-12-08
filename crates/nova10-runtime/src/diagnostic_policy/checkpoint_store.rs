// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/diagnostic_policy/checkpoint_store.rs
// Amac: Host-owned checkpoint dosya kaydi ve bozulma kontrolu
// Modul - Rust
// Version: 0.1.0
// Aciklama: Create-new, sync ve sinirli SHA-256 dogrulamali okuma
// Bagimli Oldugu Katman: Runtime | OS | Crypto

//! Experimental single-writer checkpoint file codec. The host must choose a
//! private trusted directory and filename, never from a worker proposal.
//! SHA-256 detects accidental corruption, not malicious edits or rollback.
//! Successor publication uses a same-directory hard link without overwrite.
//! Directory durability, hostile-path safety and rollback protection are not implied.

use super::{CheckpointError, DiagnosticLedger, MAX_CHECKPOINT_BYTES, MAX_DIAGNOSTIC_TASKS};
use sha2::{Digest, Sha256};
use std::{
    collections::HashSet,
    ffi::OsString,
    fs::{self, File, OpenOptions},
    io::{self, Read, Write},
    path::{Path, PathBuf},
};

pub mod anchor_transaction;

const HEADER: &[u8] = b"NOVA10-DIAGNOSTIC-CHECKPOINT/1\n";
const DIGEST_BYTES: usize = 32;
const PREFIX_BYTES: usize = HEADER.len() + DIGEST_BYTES;
const MAX_FILE_BYTES: usize = PREFIX_BYTES + MAX_CHECKPOINT_BYTES;
const CHAIN_DOMAIN: &[u8] = b"NOVA10-DIAGNOSTIC-CHAIN/1\0";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CheckpointStoreError {
    RelativePath,
    NotRegularFile,
    Io(io::ErrorKind),
    Oversized,
    InvalidFormat,
    DigestMismatch,
    InvalidPublicationPaths,
    HistoryRegression,
    NoHistoryProgress,
    ReadbackMismatch,
    PublishedCleanup(io::ErrorKind),
    InvalidGeneration,
    UnexpectedEntry,
    MissingGeneration,
    InvalidGenesis,
    AnchorMismatch,
    Checkpoint(CheckpointError),
}

fn io_error(error: io::Error) -> CheckpointStoreError {
    CheckpointStoreError::Io(error.kind())
}

fn require_absolute(path: &Path) -> Result<(), CheckpointStoreError> {
    if !path.is_absolute() {
        return Err(CheckpointStoreError::RelativePath);
    }
    Ok(())
}

fn decode(bytes: &[u8]) -> Result<DiagnosticLedger, CheckpointStoreError> {
    if bytes.len() > MAX_FILE_BYTES {
        return Err(CheckpointStoreError::Oversized);
    }
    if bytes.len() < PREFIX_BYTES || !bytes.starts_with(HEADER) {
        return Err(CheckpointStoreError::InvalidFormat);
    }
    let payload = &bytes[PREFIX_BYTES..];
    let actual: [u8; DIGEST_BYTES] = Sha256::digest(payload).into();
    if actual.as_slice() != &bytes[HEADER.len()..PREFIX_BYTES] {
        return Err(CheckpointStoreError::DigestMismatch);
    }
    DiagnosticLedger::recover_ids(payload).map_err(CheckpointStoreError::Checkpoint)
}

// @dev-id NOVA10-RUNTIME-049
// @purpose Yeni checkpoint dosyasini mevcut kayitlari ezmeden yazar.
// @reason Partial write veya onceki kaydin ustune yazilmasi replay riski olusturur.
// @contract Trusted private path; file sync only; failed writes leave evidence.
pub fn write_new(path: &Path, ledger: &DiagnosticLedger) -> Result<(), CheckpointStoreError> {
    require_absolute(path)?;
    let payload = ledger.checkpoint_ids();
    if payload.len() > MAX_CHECKPOINT_BYTES {
        return Err(CheckpointStoreError::Oversized);
    }
    let digest: [u8; DIGEST_BYTES] = Sha256::digest(payload.as_bytes()).into();
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .map_err(io_error)?;
    file.write_all(HEADER).map_err(io_error)?;
    file.write_all(&digest).map_err(io_error)?;
    file.write_all(payload.as_bytes()).map_err(io_error)?;
    file.sync_all().map_err(io_error)
}

// @dev-id NOVA10-RUNTIME-050
// @purpose Sinirli dosya okuma ve checksum sonrasi terminal ID kurtarma.
// @reason Eksik veya bozuk checkpoint bos ledger olarak kabul edilmemeli.
// @contract No fallback, authentication, approval restoration or task execution.
pub fn load(path: &Path) -> Result<DiagnosticLedger, CheckpointStoreError> {
    require_absolute(path)?;
    let file = File::open(path).map_err(io_error)?;
    if !file.metadata().map_err(io_error)?.is_file() {
        return Err(CheckpointStoreError::NotRegularFile);
    }
    let mut bytes = Vec::new();
    file.take((MAX_FILE_BYTES + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(io_error)?;
    decode(&bytes)
}

fn verify_successor(
    old: &DiagnosticLedger,
    next: &DiagnosticLedger,
) -> Result<(), CheckpointStoreError> {
    if old.tasks.keys().any(|id| !next.tasks.contains_key(id)) {
        return Err(CheckpointStoreError::HistoryRegression);
    }
    if next.len() == old.len() {
        return Err(CheckpointStoreError::NoHistoryProgress);
    }
    Ok(())
}

// @dev-id NOVA10-RUNTIME-051
// @purpose Sync edilmis successor checkpoint'i onceki kayit korunarak yayinlar.
// @reason Eksik history veya overwrite edilen checkpoint replay riskidir.
// @contract Trusted single writer; no fallback, directory sync or rollback proof.
// On any error, stop and reconcile the named files. A cleanup error may occur
// after publication. Never retry using an older checkpoint as the current one.
pub fn publish_successor(
    previous: &Path,
    staging: &Path,
    destination: &Path,
    ledger: &DiagnosticLedger,
) -> Result<(), CheckpointStoreError> {
    for path in [previous, staging, destination] {
        require_absolute(path)?;
    }
    if previous == staging
        || previous == destination
        || staging == destination
        || previous.file_name().is_none()
        || staging.file_name().is_none()
        || destination.file_name().is_none()
        || previous.parent() != staging.parent()
        || previous.parent() != destination.parent()
    {
        return Err(CheckpointStoreError::InvalidPublicationPaths);
    }
    let old = load(previous)?;
    verify_successor(&old, ledger)?;
    write_new(staging, ledger)?;
    let expected = ledger.checkpoint_ids();
    if load(staging)?.checkpoint_ids() != expected {
        return Err(CheckpointStoreError::ReadbackMismatch);
    }
    // No rename fallback: hard-link publication must not replace a destination.
    fs::hard_link(staging, destination).map_err(io_error)?;
    if load(destination)?.checkpoint_ids() != expected {
        return Err(CheckpointStoreError::ReadbackMismatch);
    }
    fs::remove_file(staging)
        .map_err(|error| CheckpointStoreError::PublishedCleanup(error.kind()))?;
    Ok(())
}

// @dev-id NOVA10-RUNTIME-052
// @purpose Host tarafindan secilen successor kaydini tam history ile dogrular.
// @reason Eksik veya bozuk yeni kayit eski kayda sessizce donmemeli.
// @contract No directory scan, automatic fallback or trusted generation anchor.
pub fn recover_successor(
    previous: &Path,
    destination: &Path,
) -> Result<DiagnosticLedger, CheckpointStoreError> {
    let old = load(previous)?;
    let next = load(destination)?;
    verify_successor(&old, &next)?;
    Ok(next)
}

fn generation_path(directory: &Path, generation: usize) -> PathBuf {
    directory.join(format!("generation-{generation:03}.bin"))
}

fn require_inventory(
    directory: &Path,
    expected_last: Option<usize>,
) -> Result<(), CheckpointStoreError> {
    require_absolute(directory)?;
    if !fs::symlink_metadata(directory).map_err(io_error)?.is_dir() {
        return Err(CheckpointStoreError::UnexpectedEntry);
    }
    let mut expected = HashSet::<OsString>::new();
    if let Some(last) = expected_last {
        if last > MAX_DIAGNOSTIC_TASKS {
            return Err(CheckpointStoreError::InvalidGeneration);
        }
        for generation in 0..=last {
            let path = generation_path(directory, generation);
            expected.insert(path.file_name().expect("fixed generation name").to_owned());
        }
    }
    // Reject on the first unexpected entry; no unbounded directory collection.
    for entry in fs::read_dir(directory).map_err(io_error)? {
        let entry = entry.map_err(io_error)?;
        if !expected.remove(&entry.file_name()) || !entry.file_type().map_err(io_error)?.is_file() {
            return Err(CheckpointStoreError::UnexpectedEntry);
        }
    }
    if !expected.is_empty() {
        return Err(CheckpointStoreError::MissingGeneration);
    }
    Ok(())
}

// @dev-id NOVA10-RUNTIME-053
// @purpose Yalniz acik host karari ile bos checkpoint zinciri olusturur.
// @reason Eksik history otomatik yeni ledger olarak yorumlanmamali.
// @contract Existing dedicated trusted directory; no automatic initialization.
pub fn initialize_chain(directory: &Path) -> Result<(), CheckpointStoreError> {
    require_inventory(directory, None)?;
    write_new(&generation_path(directory, 0), &DiagnosticLedger::default())
}

// @dev-id NOVA10-RUNTIME-054
// @purpose Beklenen tum nesilleri sirayla ve kayipsiz history ile dogrular.
// @reason Eksik nesil veya belirsiz staging dosyasi replay riskini arttirir.
// @contract Expected tip is trusted host input, not a durable rollback anchor.
pub fn recover_chain(
    directory: &Path,
    expected_last: usize,
) -> Result<DiagnosticLedger, CheckpointStoreError> {
    recover_chain_state(directory, expected_last, None).map(|(ledger, _)| ledger)
}

/// Expected chain identity from a separately trusted host record.
/// The digest is public and is not a signature or authorization token.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct HeadAnchor {
    generation: usize,
    digest: [u8; DIGEST_BYTES],
}

impl HeadAnchor {
    pub fn from_trusted_parts(
        generation: usize,
        digest: [u8; DIGEST_BYTES],
    ) -> Result<Self, CheckpointStoreError> {
        if generation > MAX_DIAGNOSTIC_TASKS {
            return Err(CheckpointStoreError::InvalidGeneration);
        }
        Ok(Self { generation, digest })
    }

    pub fn generation(&self) -> usize {
        self.generation
    }

    pub fn digest(&self) -> [u8; DIGEST_BYTES] {
        self.digest
    }
}

fn chain_step(
    previous: [u8; DIGEST_BYTES],
    generation: usize,
    ledger: &DiagnosticLedger,
) -> [u8; DIGEST_BYTES] {
    let payload_digest = Sha256::digest(ledger.checkpoint_ids().as_bytes());
    let mut hasher = Sha256::new();
    hasher.update(CHAIN_DOMAIN);
    hasher.update(previous);
    hasher.update((generation as u64).to_be_bytes());
    hasher.update(payload_digest);
    hasher.finalize().into()
}

fn recover_chain_state(
    directory: &Path,
    expected_last: usize,
    previous: Option<HeadAnchor>,
) -> Result<(DiagnosticLedger, HeadAnchor), CheckpointStoreError> {
    if previous.is_some_and(|anchor| anchor.generation.checked_add(1) != Some(expected_last)) {
        return Err(CheckpointStoreError::InvalidGeneration);
    }
    require_inventory(directory, Some(expected_last))?;
    let mut current = load(&generation_path(directory, 0))?;
    if !current.is_empty() {
        return Err(CheckpointStoreError::InvalidGenesis);
    }
    let mut digest = chain_step([0; DIGEST_BYTES], 0, &current);
    for generation in 1..=expected_last {
        if previous.is_some_and(|anchor| {
            anchor.generation == generation - 1 && anchor.digest != digest
        }) {
            return Err(CheckpointStoreError::AnchorMismatch);
        }
        let next = load(&generation_path(directory, generation))?;
        verify_successor(&current, &next)?;
        digest = chain_step(digest, generation, &next);
        current = next;
    }
    let anchor = HeadAnchor::from_trusted_parts(expected_last, digest)?;
    Ok((current, anchor))
}

// @dev-id NOVA10-RUNTIME-056
// @purpose Zincirin tum nesillerini guvenilir host digest'i ile karsilastirir.
// @reason Ayni nesil numarasi ve son ID listesi farkli history'yi gizleyebilir.
// @contract Caller must supply independently trusted current anchor; no fallback.
pub fn recover_anchored_chain(
    directory: &Path,
    anchor: HeadAnchor,
) -> Result<DiagnosticLedger, CheckpointStoreError> {
    let (ledger, actual) = recover_chain_state(directory, anchor.generation, None)?;
    if actual != anchor {
        return Err(CheckpointStoreError::AnchorMismatch);
    }
    Ok(ledger)
}

// @dev-id NOVA10-RUNTIME-061
// @purpose Pending recovery sirasinda onceki ve yeni anchor'i ayni zincirde dogrular.
// @reason Gecerli son digest tutarsiz predecessor kaydini gizlememeli.
// @contract No mutation, rollback or anchor repair; exact consecutive anchors only.
fn recover_pending_chain(
    directory: &Path,
    previous: HeadAnchor,
    next: HeadAnchor,
) -> Result<DiagnosticLedger, CheckpointStoreError> {
    let (ledger, actual) = recover_chain_state(directory, next.generation, Some(previous))?;
    if actual != next {
        return Err(CheckpointStoreError::AnchorMismatch);
    }
    Ok(ledger)
}

// @dev-id NOVA10-RUNTIME-057
// @purpose Acik genesis olusturma ve beklenen ilk chain anchor.
// @contract Not a durable anchor store; host must retain the returned anchor.
pub fn initialize_anchored_chain(directory: &Path) -> Result<HeadAnchor, CheckpointStoreError> {
    initialize_chain(directory)?;
    let anchor = HeadAnchor::from_trusted_parts(
        0,
        chain_step([0; DIGEST_BYTES], 0, &DiagnosticLedger::default()),
    )?;
    recover_anchored_chain(directory, anchor)?;
    Ok(anchor)
}

// @dev-id NOVA10-RUNTIME-058
// @purpose Yalniz dogrulanmis anchor uzerinden yeni history yayinlar.
// @reason Yeni anchor diskten korlemesine turetilmemeli.
// @contract No automatic retry or durable anchor commit; stop on uncertainty.
pub fn publish_anchored_generation(
    directory: &Path,
    anchor: HeadAnchor,
    ledger: &DiagnosticLedger,
) -> Result<HeadAnchor, CheckpointStoreError> {
    let current = recover_anchored_chain(directory, anchor)?;
    verify_successor(&current, ledger)?;
    let next = anchor.generation + 1;
    let expected = HeadAnchor::from_trusted_parts(next, chain_step(anchor.digest, next, ledger))?;
    publish_next_generation(directory, anchor.generation, ledger)?;
    recover_pending_chain(directory, anchor, expected)?;
    Ok(expected)
}

// @dev-id NOVA10-RUNTIME-055
// @purpose Dogrulanmis zincir ucuna tek yeni nesil ekler.
// @reason Belirsiz disk durumu veya eski history ile publication yapilmamali.
// @contract Single trusted writer; caller must reconcile any uncertain result.
pub fn publish_next_generation(
    directory: &Path,
    expected_last: usize,
    ledger: &DiagnosticLedger,
) -> Result<usize, CheckpointStoreError> {
    let current = recover_chain(directory, expected_last)?;
    verify_successor(&current, ledger)?;
    let next = expected_last + 1;
    if next > MAX_DIAGNOSTIC_TASKS {
        return Err(CheckpointStoreError::InvalidGeneration);
    }
    let staging = directory.join("generation.pending");
    publish_successor(
        &generation_path(directory, expected_last),
        &staging,
        &generation_path(directory, next),
        ledger,
    )?;
    Ok(next)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::diagnostic_policy::{DiagnosticProposal, DiagnosticStatus};
    use nova10_ipc::encode_frame;
    use std::time::Instant;

    struct TestDir(PathBuf);

    impl TestDir {
        fn create() -> Self {
            let mut random = [0; 16];
            getrandom::fill(&mut random).unwrap();
            let name = format!("nova10-checkpoint-{:032x}", u128::from_be_bytes(random));
            let path = std::env::temp_dir().join(name);
            fs::create_dir(&path).unwrap();
            Self(path)
        }

        fn checkpoint(&self) -> PathBuf {
            self.0.join("checkpoint.bin")
        }
    }

    impl Drop for TestDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn file_round_trip_does_not_restore_approval() {
        let dir = TestDir::create();
        let path = dir.checkpoint();
        let frame = encode_frame("1\nREQUEST\ntask-1\nCOUNT_UTF8_BYTES\nprivate").unwrap();
        let mut ledger = DiagnosticLedger::default();
        let proposal = DiagnosticProposal::parse(&frame).unwrap();
        let id = ledger.submit(proposal).unwrap();
        ledger.approve(&id, Instant::now()).unwrap();
        write_new(&path, &ledger).unwrap();
        let recovered = load(&path).unwrap();
        assert_eq!(recovered.status(&id), Some(DiagnosticStatus::Recovered));
        assert_eq!(recovered.checkpoint_ids(), ledger.checkpoint_ids());
        assert!(recovered.pending_proposal(&id).is_none());
    }

    #[test]
    fn refuses_to_replace_existing_checkpoint() {
        let dir = TestDir::create();
        let path = dir.checkpoint();
        let ledger = DiagnosticLedger::default();
        write_new(&path, &ledger).unwrap();
        let original = fs::read(&path).unwrap();
        assert_eq!(
            write_new(&path, &ledger),
            Err(CheckpointStoreError::Io(io::ErrorKind::AlreadyExists))
        );
        assert_eq!(fs::read(&path).unwrap(), original);
    }

    #[test]
    fn corrupted_and_truncated_files_are_rejected() {
        let dir = TestDir::create();
        let path = dir.checkpoint();
        write_new(&path, &DiagnosticLedger::default()).unwrap();
        let original = fs::read(&path).unwrap();
        let mut damaged = original.clone();
        damaged[HEADER.len()] ^= 1;
        fs::write(&path, damaged).unwrap();
        assert!(matches!(
            load(&path),
            Err(CheckpointStoreError::DigestMismatch)
        ));
        for length in [0, HEADER.len(), original.len() - 1] {
            fs::write(&path, &original[..length]).unwrap();
            assert!(load(&path).is_err());
        }
        fs::write(&path, vec![0; MAX_FILE_BYTES + 1]).unwrap();
        assert!(matches!(load(&path), Err(CheckpointStoreError::Oversized)));
    }

    #[test]
    fn missing_and_relative_paths_never_return_empty_history() {
        let dir = TestDir::create();
        assert!(matches!(
            load(&dir.checkpoint()),
            Err(CheckpointStoreError::Io(io::ErrorKind::NotFound))
        ));
        let relative = Path::new("checkpoint.bin");
        assert!(matches!(
            load(relative),
            Err(CheckpointStoreError::RelativePath)
        ));
        assert_eq!(
            write_new(relative, &DiagnosticLedger::default()),
            Err(CheckpointStoreError::RelativePath)
        );
    }

    fn submit(ledger: &mut DiagnosticLedger, name: &str) {
        let frame = encode_frame(&format!("1\nREQUEST\n{name}\nCOUNT_UTF8_BYTES\nabc")).unwrap();
        let proposal = DiagnosticProposal::parse(&frame).unwrap();
        ledger.submit(proposal).unwrap();
    }

    #[test]
    fn successor_publication_preserves_previous_and_recovers_all_ids() {
        let dir = TestDir::create();
        let previous = dir.checkpoint();
        let staging = dir.0.join("next.pending");
        let destination = dir.0.join("next.bin");
        let mut ledger = DiagnosticLedger::default();
        submit(&mut ledger, "task-a");
        write_new(&previous, &ledger).unwrap();
        let original = fs::read(&previous).unwrap();
        submit(&mut ledger, "task-b");
        publish_successor(&previous, &staging, &destination, &ledger).unwrap();
        assert_eq!(fs::read(&previous).unwrap(), original);
        assert!(!staging.exists());
        let recovered = recover_successor(&previous, &destination).unwrap();
        assert_eq!(recovered.checkpoint_ids(), ledger.checkpoint_ids());
        assert_eq!(recovered.len(), 2);
    }

    #[test]
    fn successor_rejects_history_loss_and_unchanged_history() {
        let dir = TestDir::create();
        let previous = dir.checkpoint();
        let staging = dir.0.join("next.pending");
        let destination = dir.0.join("next.bin");
        let mut ledger = DiagnosticLedger::default();
        submit(&mut ledger, "task-a");
        write_new(&previous, &ledger).unwrap();
        assert_eq!(
            publish_successor(&previous, &staging, &destination, &ledger),
            Err(CheckpointStoreError::NoHistoryProgress)
        );
        let mut wrong = DiagnosticLedger::default();
        submit(&mut wrong, "task-b");
        assert_eq!(
            publish_successor(&previous, &staging, &destination, &wrong),
            Err(CheckpointStoreError::HistoryRegression)
        );
        assert!(!staging.exists());
        assert!(!destination.exists());
        write_new(&destination, &wrong).unwrap();
        assert!(matches!(
            recover_successor(&previous, &destination),
            Err(CheckpointStoreError::HistoryRegression)
        ));
    }

    #[test]
    fn existing_destination_is_never_replaced() {
        let dir = TestDir::create();
        let previous = dir.checkpoint();
        let staging = dir.0.join("next.pending");
        let destination = dir.0.join("next.bin");
        let mut ledger = DiagnosticLedger::default();
        write_new(&previous, &ledger).unwrap();
        fs::write(&destination, b"existing").unwrap();
        submit(&mut ledger, "task-a");
        assert_eq!(
            publish_successor(&previous, &staging, &destination, &ledger),
            Err(CheckpointStoreError::Io(io::ErrorKind::AlreadyExists))
        );
        assert_eq!(fs::read(&destination).unwrap(), b"existing");
        assert!(staging.exists());
    }

    #[test]
    fn partial_staging_never_becomes_published_history() {
        let dir = TestDir::create();
        let previous = dir.checkpoint();
        let staging = dir.0.join("next.pending");
        let destination = dir.0.join("next.bin");
        let mut ledger = DiagnosticLedger::default();
        write_new(&previous, &ledger).unwrap();
        submit(&mut ledger, "task-a");
        fs::write(&staging, HEADER).unwrap();
        assert_eq!(
            publish_successor(&previous, &staging, &destination, &ledger),
            Err(CheckpointStoreError::Io(io::ErrorKind::AlreadyExists))
        );
        assert!(matches!(
            recover_successor(&previous, &destination),
            Err(CheckpointStoreError::Io(io::ErrorKind::NotFound))
        ));
        assert!(load(&staging).is_err());
        assert_eq!(fs::read(&staging).unwrap(), HEADER);
        assert!(!destination.exists());
    }

    #[test]
    fn chain_initialization_is_explicit_and_never_overwrites() {
        let dir = TestDir::create();
        assert!(matches!(
            recover_chain(&dir.0, 0),
            Err(CheckpointStoreError::MissingGeneration)
        ));
        initialize_chain(&dir.0).unwrap();
        assert!(recover_chain(&dir.0, 0).unwrap().is_empty());
        assert_eq!(
            initialize_chain(&dir.0),
            Err(CheckpointStoreError::UnexpectedEntry)
        );
    }

    #[test]
    fn chain_recovers_all_generations_without_restoring_approvals() {
        let dir = TestDir::create();
        initialize_chain(&dir.0).unwrap();
        let mut ledger = DiagnosticLedger::default();
        submit(&mut ledger, "task-a");
        let first = publish_next_generation(&dir.0, 0, &ledger).unwrap();
        assert_eq!(first, 1);
        submit(&mut ledger, "task-b");
        let second = publish_next_generation(&dir.0, first, &ledger).unwrap();
        assert_eq!(second, 2);
        let recovered = recover_chain(&dir.0, second).unwrap();
        assert_eq!(recovered.checkpoint_ids(), ledger.checkpoint_ids());
        let id = nova10_core::RequestId::parse("task-a").unwrap();
        assert_eq!(recovered.status(&id), Some(DiagnosticStatus::Recovered));
        assert!(matches!(
            recover_chain(&dir.0, first),
            Err(CheckpointStoreError::UnexpectedEntry)
        ));
        fs::remove_file(generation_path(&dir.0, first)).unwrap();
        assert!(matches!(
            recover_chain(&dir.0, second),
            Err(CheckpointStoreError::MissingGeneration)
        ));
    }

    #[test]
    fn chain_rejects_staging_and_out_of_range_tip() {
        let dir = TestDir::create();
        initialize_chain(&dir.0).unwrap();
        fs::write(dir.0.join("generation.pending"), HEADER).unwrap();
        assert!(matches!(
            recover_chain(&dir.0, 0),
            Err(CheckpointStoreError::UnexpectedEntry)
        ));
        assert!(matches!(
            recover_chain(&dir.0, MAX_DIAGNOSTIC_TASKS + 1),
            Err(CheckpointStoreError::InvalidGeneration)
        ));
    }

    #[test]
    fn chain_rejects_valid_but_regressed_history_and_invalid_genesis() {
        let dir = TestDir::create();
        initialize_chain(&dir.0).unwrap();
        let mut ledger = DiagnosticLedger::default();
        submit(&mut ledger, "task-a");
        publish_next_generation(&dir.0, 0, &ledger).unwrap();
        let mut wrong = DiagnosticLedger::default();
        submit(&mut wrong, "task-b");
        write_new(&generation_path(&dir.0, 2), &wrong).unwrap();
        assert!(matches!(
            recover_chain(&dir.0, 2),
            Err(CheckpointStoreError::HistoryRegression)
        ));
        let other = TestDir::create();
        write_new(&generation_path(&other.0, 0), &wrong).unwrap();
        assert!(matches!(
            recover_chain(&other.0, 0),
            Err(CheckpointStoreError::InvalidGenesis)
        ));
    }

    #[test]
    fn anchored_chain_recovers_exact_history_and_rejects_stale_anchor() {
        let dir = TestDir::create();
        let genesis = initialize_anchored_chain(&dir.0).unwrap();
        let mut ledger = DiagnosticLedger::default();
        submit(&mut ledger, "task-a");
        let first = publish_anchored_generation(&dir.0, genesis, &ledger).unwrap();
        assert_eq!(first.generation(), 1);
        submit(&mut ledger, "task-b");
        let second = publish_anchored_generation(&dir.0, first, &ledger).unwrap();
        let imported =
            HeadAnchor::from_trusted_parts(second.generation(), second.digest()).unwrap();
        let recovered = recover_anchored_chain(&dir.0, imported).unwrap();
        assert_eq!(recovered.checkpoint_ids(), ledger.checkpoint_ids());
        assert!(matches!(
            recover_anchored_chain(&dir.0, first),
            Err(CheckpointStoreError::UnexpectedEntry)
        ));
        fs::remove_file(generation_path(&dir.0, 2)).unwrap();
        assert!(matches!(
            recover_anchored_chain(&dir.0, second),
            Err(CheckpointStoreError::MissingGeneration)
        ));
    }

    #[test]
    fn anchor_rejects_rewritten_intermediate_generation_with_same_tip() {
        let dir = TestDir::create();
        let genesis = initialize_anchored_chain(&dir.0).unwrap();
        let mut ledger = DiagnosticLedger::default();
        submit(&mut ledger, "task-a");
        let first = publish_anchored_generation(&dir.0, genesis, &ledger).unwrap();
        submit(&mut ledger, "task-b");
        let second = publish_anchored_generation(&dir.0, first, &ledger).unwrap();
        let intermediate = generation_path(&dir.0, 1);
        fs::remove_file(&intermediate).unwrap();
        let mut replacement = DiagnosticLedger::default();
        submit(&mut replacement, "task-b");
        write_new(&intermediate, &replacement).unwrap();
        let unanchored = recover_chain(&dir.0, 2).unwrap();
        assert_eq!(unanchored.checkpoint_ids(), ledger.checkpoint_ids());
        assert!(matches!(
            recover_anchored_chain(&dir.0, second),
            Err(CheckpointStoreError::AnchorMismatch)
        ));
        submit(&mut ledger, "task-c");
        assert_eq!(
            publish_anchored_generation(&dir.0, second, &ledger),
            Err(CheckpointStoreError::AnchorMismatch)
        );
        assert!(!generation_path(&dir.0, 3).exists());
    }

    #[test]
    fn anchor_rejects_same_generation_alternative_history() {
        let dir = TestDir::create();
        let genesis = initialize_anchored_chain(&dir.0).unwrap();
        let mut ledger = DiagnosticLedger::default();
        submit(&mut ledger, "task-a");
        let first = publish_anchored_generation(&dir.0, genesis, &ledger).unwrap();
        let path = generation_path(&dir.0, 1);
        fs::remove_file(&path).unwrap();
        let mut replacement = DiagnosticLedger::default();
        submit(&mut replacement, "task-b");
        write_new(&path, &replacement).unwrap();
        assert!(recover_chain(&dir.0, 1).is_ok());
        assert!(matches!(
            recover_anchored_chain(&dir.0, first),
            Err(CheckpointStoreError::AnchorMismatch)
        ));
    }
}
