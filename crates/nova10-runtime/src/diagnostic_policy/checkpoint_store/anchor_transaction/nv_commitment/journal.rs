// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/diagnostic_policy/checkpoint_store/anchor_transaction/nv_commitment/journal.rs
// Amac: NV Extend intent journal ve kesinti siniflandirmasi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Sinirli immutable journal snapshot ve harici digest dogrulamasi
// Bagimli Oldugu Katman: Runtime | Storage | Crypto

//! Experimental journal snapshots for a single trusted writer and directory.
//! No TPM I/O, automatic retry, deletion, directory durability or admission.
//! A fresh authenticated observation of the enrolled device is required.

use super::{genesis, AnchorState, Commitment, CommitmentError, Enrollment, DIGEST_BYTES};
use std::{
    fs::{self, File, OpenOptions},
    io::{self, Read, Write},
    path::Path,
};

pub mod recovery;

const HEADER: &[u8] = b"NOVA10-NV-JOURNAL/1\n";
const MAX_RECORDS: usize = super::MAX_TRANSITIONS + 1;
const MAX_RECORD_BYTES: usize = 128;
const MAX_BYTES: usize = HEADER.len() + 3 + MAX_RECORDS * (2 + MAX_RECORD_BYTES);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum JournalError {
    InvalidFormat,
    InvalidHistory,
    RelativePath,
    NotRegularFile,
    Io(io::ErrorKind),
    Commitment(CommitmentError),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RecoveryState {
    Clean(Commitment),
    IntentNotObserved,
    IntentObserved(Commitment),
}

/// An immutable snapshot; an observed intent still requires a new committed
/// snapshot and independent verification before use.
#[derive(Debug, PartialEq, Eq)]
pub struct Journal {
    committed: Vec<AnchorState>,
    intent: Option<AnchorState>,
}

impl Journal {
    // @dev-id NOVA10-RUNTIME-069
    // @purpose Tek bekleyen intent ve sinirli exact transition zincirini saklar.
    // @contract Journal contents alone are not trusted hardware evidence.
    pub fn new(
        committed: Vec<AnchorState>,
        intent: Option<AnchorState>,
    ) -> Result<Self, JournalError> {
        if committed.is_empty()
            || committed.len() > MAX_RECORDS
            || (intent.is_some() && committed.len() == MAX_RECORDS)
            || committed[0] != genesis().map_err(JournalError::Commitment)?
        {
            return Err(JournalError::InvalidHistory);
        }
        for pair in committed.windows(2) {
            pair[0]
                .validate_successor(pair[1])
                .map_err(|_| JournalError::InvalidHistory)?;
        }
        if let Some(next) = intent {
            committed[committed.len() - 1]
                .validate_successor(next)
                .map_err(|_| JournalError::InvalidHistory)?;
        }
        Ok(Self { committed, intent })
    }

    pub fn encode(&self) -> Result<Vec<u8>, JournalError> {
        let mut bytes = HEADER.to_vec();
        bytes.extend_from_slice(&(self.committed.len() as u16).to_be_bytes());
        bytes.push(u8::from(self.intent.is_some()));
        for state in self.committed.iter().copied().chain(self.intent) {
            let encoded = state.encode().map_err(|_| JournalError::InvalidHistory)?;
            if encoded.len() > MAX_RECORD_BYTES {
                return Err(JournalError::InvalidFormat);
            }
            bytes.extend_from_slice(&(encoded.len() as u16).to_be_bytes());
            bytes.extend_from_slice(&encoded);
        }
        Ok(bytes)
    }

    pub fn decode(bytes: &[u8]) -> Result<Self, JournalError> {
        if bytes.len() > MAX_BYTES {
            return Err(JournalError::InvalidFormat);
        }
        let mut body = bytes
            .strip_prefix(HEADER)
            .ok_or(JournalError::InvalidFormat)?;
        let count = read_count(&mut body)?;
        let flag = take(&mut body, 1)?[0];
        if count == 0 || count > MAX_RECORDS || flag > 1 {
            return Err(JournalError::InvalidFormat);
        }
        if flag == 1 && count == MAX_RECORDS {
            return Err(JournalError::InvalidFormat);
        }
        let mut committed = Vec::with_capacity(count);
        for _ in 0..count {
            committed.push(read_state(&mut body)?);
        }
        let intent = if flag == 1 {
            Some(read_state(&mut body)?)
        } else {
            None
        };
        if !body.is_empty() {
            return Err(JournalError::InvalidFormat);
        }
        Self::new(committed, intent)
    }

    // @dev-id NOVA10-RUNTIME-070
    // @purpose Fresh NV digest ile intent oncesi ve sonrasi durumu ayirt eder.
    // @reason Belirsiz extend islemi korlemesine tekrar edilmemeli.
    // @contract Classification only; neither intent result authorizes execution.
    pub fn inspect(
        &self,
        enrollment: Enrollment,
        observed: [u8; DIGEST_BYTES],
    ) -> Result<RecoveryState, JournalError> {
        let mut cursor = Commitment::initial(enrollment).map_err(JournalError::Commitment)?;
        for &record in &self.committed[1..] {
            let (_, next) = cursor.successor(record).map_err(JournalError::Commitment)?;
            cursor = next;
        }
        if let Some(intent) = self.intent {
            let (_, next) = cursor.successor(intent).map_err(JournalError::Commitment)?;
            if observed == cursor.digest() {
                return Ok(RecoveryState::IntentNotObserved);
            }
            if observed == next.digest() {
                return Ok(RecoveryState::IntentObserved(next));
            }
        } else if observed == cursor.digest() {
            return Ok(RecoveryState::Clean(cursor));
        }
        Err(JournalError::Commitment(
            CommitmentError::ObservationMismatch,
        ))
    }
}

fn take<'a>(bytes: &mut &'a [u8], length: usize) -> Result<&'a [u8], JournalError> {
    if bytes.len() < length {
        return Err(JournalError::InvalidFormat);
    }
    let (prefix, rest) = bytes.split_at(length);
    *bytes = rest;
    Ok(prefix)
}

fn read_count(bytes: &mut &[u8]) -> Result<usize, JournalError> {
    let raw = take(bytes, 2)?;
    Ok(usize::from(u16::from_be_bytes([raw[0], raw[1]])))
}

fn read_state(bytes: &mut &[u8]) -> Result<AnchorState, JournalError> {
    let length = read_count(bytes)?;
    if length == 0 || length > MAX_RECORD_BYTES {
        return Err(JournalError::InvalidFormat);
    }
    AnchorState::decode(take(bytes, length)?).map_err(|_| JournalError::InvalidFormat)
}

fn io_error(error: io::Error) -> JournalError {
    JournalError::Io(error.kind())
}

fn absolute(path: &Path) -> Result<(), JournalError> {
    if !path.is_absolute() {
        return Err(JournalError::RelativePath);
    }
    Ok(())
}

// @dev-id NOVA10-RUNTIME-071
// @purpose Journal snapshot mevcut dosyayi ezmeden sync ile yazar.
// @contract Host-owned private path; failure leaves evidence; no dir sync.
pub fn write_new(path: &Path, journal: &Journal) -> Result<(), JournalError> {
    absolute(path)?;
    let bytes = journal.encode()?;
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .map_err(io_error)?;
    file.write_all(&bytes).map_err(io_error)?;
    file.sync_all().map_err(io_error)
}

// @dev-id NOVA10-RUNTIME-072
// @purpose Sinirli snapshot okuma ve kesin format dogrulamasi.
// @contract No discovery, fallback or hostile-path race protection.
pub fn load(path: &Path) -> Result<Journal, JournalError> {
    absolute(path)?;
    if !fs::symlink_metadata(path).map_err(io_error)?.is_file() {
        return Err(JournalError::NotRegularFile);
    }
    let file = File::open(path).map_err(io_error)?;
    if !file.metadata().map_err(io_error)?.is_file() {
        return Err(JournalError::NotRegularFile);
    }
    let mut bytes = Vec::new();
    file.take((MAX_BYTES + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(io_error)?;
    Journal::decode(&bytes)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::diagnostic_policy::checkpoint_store::HeadAnchor;

    fn fixture() -> (Enrollment, Commitment, AnchorState, Commitment) {
        let enrollment =
            Enrollment::from_trusted_parts([1; DIGEST_BYTES], [0; DIGEST_BYTES]).unwrap();
        let initial = Commitment::initial(enrollment).unwrap();
        let AnchorState::Stable(previous) = initial.state() else {
            panic!("expected genesis");
        };
        let next = HeadAnchor::from_trusted_parts(1, [2; DIGEST_BYTES]).unwrap();
        let pending = AnchorState::Pending { previous, next };
        let (_, advanced) = initial.successor(pending).unwrap();
        (enrollment, initial, pending, advanced)
    }

    #[test]
    fn journal_distinguishes_both_sides_of_uncertain_extend() {
        let (enrollment, initial, pending, advanced) = fixture();
        let journal = Journal::new(vec![initial.state()], Some(pending)).unwrap();
        assert_eq!(
            journal.inspect(enrollment, initial.digest()),
            Ok(RecoveryState::IntentNotObserved)
        );
        assert_eq!(
            journal.inspect(enrollment, advanced.digest()),
            Ok(RecoveryState::IntentObserved(advanced))
        );
        let committed = Journal::new(vec![initial.state(), pending], None).unwrap();
        assert_eq!(
            committed.inspect(enrollment, advanced.digest()),
            Ok(RecoveryState::Clean(advanced))
        );
        assert!(committed.inspect(enrollment, initial.digest()).is_err());
        assert!(journal.inspect(enrollment, [9; DIGEST_BYTES]).is_err());
    }

    #[test]
    fn journal_codec_rejects_truncation_trailing_bytes_and_invalid_chain() {
        let (_, initial, pending, _) = fixture();
        let journal = Journal::new(vec![initial.state()], Some(pending)).unwrap();
        let bytes = journal.encode().unwrap();
        assert_eq!(Journal::decode(&bytes).unwrap(), journal);
        for end in 0..bytes.len() {
            assert!(Journal::decode(&bytes[..end]).is_err());
        }
        let mut extra = bytes;
        extra.push(0);
        assert!(Journal::decode(&extra).is_err());
        assert!(Journal::new(vec![initial.state()], Some(initial.state())).is_err());
        assert!(Journal::new(vec![], Some(pending)).is_err());
    }

    #[test]
    fn journal_snapshot_never_replaces_existing_file() {
        let (_, initial, pending, _) = fixture();
        let journal = Journal::new(vec![initial.state()], Some(pending)).unwrap();
        let mut random = [0; 16];
        getrandom::fill(&mut random).unwrap();
        let name = format!("nova10-nv-journal-{:032x}", u128::from_be_bytes(random));
        let directory = std::env::temp_dir().join(name);
        fs::create_dir(&directory).unwrap();
        let path = directory.join("intent.bin");
        write_new(&path, &journal).unwrap();
        assert_eq!(load(&path).unwrap(), journal);
        assert_eq!(
            write_new(&path, &journal),
            Err(JournalError::Io(io::ErrorKind::AlreadyExists))
        );
        fs::write(&path, HEADER).unwrap();
        assert!(load(&path).is_err());
        fs::remove_dir_all(directory).unwrap();
    }
}
