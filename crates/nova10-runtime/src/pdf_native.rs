// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/pdf_native.rs
// Amac: Pinli PDF runtime icin sabit native host ve byte custody.
// Modul - Rust | BURAK DEV STANDARD
//! Windows-only native candidate: no CLI/HTTP/product admission. The
//! composition layer must separately authorize a user's selected bytes.
//! No caller-provided command, executable, network endpoint or writable
//! guest mapping. No fallback to a general Python or WASI runner.

use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs::{self, File, Metadata},
    io::Read,
    path::{Path, PathBuf},
};

pub const PDF_MANIFEST_SHA: &str =
    "6dd3734cd81b4af6731fc3f6f97e0c6540c56faa3667468bbe30b93d92eee1d6";
pub const PDF_INVENTORY_SHA: &str =
    "76afe2153ab34ff203d0ef8d730baa27578a07a0c080f3df5d03533ae3bb9b5f";
const MANIFEST: &str = "runtime-manifest.json";
const INVENTORY: &str = "runtime-inventory.tsv";
const FILE_COUNT: usize = 41;
const MAX_FILE: u64 = 32 * 1024 * 1024;
const MAX_TOTAL: u64 = 100 * 1024 * 1024;
const REQUIRED: [&str; 9] = [
    "python.exe",
    "python314.dll",
    "python314.zip",
    "python314._pth",
    "pypdf.whl",
    "pdf_text_worker.py",
    "LICENSE.txt",
    "LICENSE.pypdf.txt",
    "NOTICE-PDF-QA.txt",
];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PdfNativeError {
    Missing,
    NonPlain,
    Inventory,
    Integrity,
    Limit,
    Source,
    Cancelled,
    Boundary,
    Stage,
    Deadline,
    ParserRejected,
    Frame,
    Cleanup,
}

pub struct VerifiedPdfRuntime {
    // Keep the exact verified payload in host-owned memory. Never reopen
    // an installation pathname when starting an admitted PDF operation.
    files: BTreeMap<String, Vec<u8>>,
}

impl VerifiedPdfRuntime {
    /// Trusted composition or fixed QA only. This does not grant any
    /// document permission and does not execute anything.
    pub fn verify(root: &Path) -> Result<Self, PdfNativeError> {
        verify(root, PDF_MANIFEST_SHA, PDF_INVENTORY_SHA, FILE_COUNT)
    }

    pub fn file_count(&self) -> usize {
        self.files.len() - 2
    }
}

fn digest(data: &[u8]) -> String {
    format!("{:x}", Sha256::digest(data))
}

/// Exact source fingerprint for bounded PDF bytes, not an admission grant.
pub fn source_fingerprint(data: &[u8]) -> Result<String, PdfNativeError> {
    if data.len() > 16 * 1024 * 1024 || !data.starts_with(b"%PDF-") {
        return Err(PdfNativeError::Source);
    }
    Ok(digest(data))
}

fn is_hash(hash: &str) -> bool {
    hash.len() == 64
        && hash
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn name_ok(name: &str) -> bool {
    let stem = name.split('.').next().unwrap_or("").to_ascii_uppercase();
    let reserved = matches!(stem.as_str(), "CON" | "PRN" | "AUX" | "NUL")
        || ((stem.starts_with("COM") || stem.starts_with("LPT"))
            && stem.len() == 4
            && matches!(stem.as_bytes().last(), Some(b'1'..=b'9')));
    !reserved
        && !name.is_empty()
        && name.len() <= 128
        && name
            .as_bytes()
            .first()
            .is_some_and(|b| b.is_ascii_alphanumeric() || *b == b'_')
        && !name.ends_with('.')
        && name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b".-_".contains(&b))
}

fn plain(info: &Metadata) -> bool {
    if info.file_type().is_symlink() {
        return false;
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if info.file_attributes() & 0x400 != 0 {
            return false;
        }
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        if info.is_file() && info.nlink() != 1 {
            return false;
        }
    }
    info.is_file() || info.is_dir()
}

fn read_bounded(path: &Path, cap: u64) -> Result<Vec<u8>, PdfNativeError> {
    let meta = fs::symlink_metadata(path).map_err(|_| PdfNativeError::Missing)?;
    if !meta.is_file() || !plain(&meta) {
        return Err(PdfNativeError::NonPlain);
    }
    if meta.len() > cap {
        return Err(PdfNativeError::Limit);
    }
    let file = File::open(path).map_err(|_| PdfNativeError::Missing)?;
    let opened = file.metadata().map_err(|_| PdfNativeError::Missing)?;
    if !opened.is_file() || !plain(&opened) || opened.len() != meta.len() {
        return Err(PdfNativeError::NonPlain);
    }
    let mut bytes = Vec::new();
    file.take(cap + 1)
        .read_to_end(&mut bytes)
        .map_err(|_| PdfNativeError::Missing)?;
    if bytes.len() as u64 != meta.len() || bytes.len() as u64 > cap {
        return Err(PdfNativeError::Integrity);
    }
    Ok(bytes)
}

fn parse_inventory(raw: &[u8], count: usize) -> Result<BTreeMap<String, String>, PdfNativeError> {
    let text = std::str::from_utf8(raw).map_err(|_| PdfNativeError::Inventory)?;
    if !text.is_ascii() || !text.ends_with('\n') || text.contains('\r') || count > 64 {
        return Err(PdfNativeError::Inventory);
    }
    let mut rows = BTreeMap::new();
    let mut folded = BTreeSet::new();
    let mut previous = "";
    for line in text.split_terminator('\n') {
        let (hash, name) = line.split_once('\t').ok_or(PdfNativeError::Inventory)?;
        if !is_hash(hash)
            || !name_ok(name)
            || matches!(name, MANIFEST | INVENTORY)
            || name <= previous
            || !folded.insert(name.to_ascii_lowercase())
            || rows.len() >= count
        {
            return Err(PdfNativeError::Inventory);
        }
        rows.insert(name.to_owned(), hash.to_owned());
        previous = name;
    }
    if rows.len() != count || REQUIRED.iter().any(|name| !rows.contains_key(*name)) {
        return Err(PdfNativeError::Inventory);
    }
    Ok(rows)
}

fn flat_files(root: &Path, count: usize) -> Result<BTreeMap<String, PathBuf>, PdfNativeError> {
    let info = fs::symlink_metadata(root).map_err(|_| PdfNativeError::Missing)?;
    if !root.is_absolute() || !info.is_dir() || !plain(&info) {
        return Err(PdfNativeError::NonPlain);
    }
    let mut actual = BTreeMap::new();
    let mut folded = BTreeSet::new();
    for entry in fs::read_dir(root).map_err(|_| PdfNativeError::Missing)? {
        let entry = entry.map_err(|_| PdfNativeError::Missing)?;
        let name = entry
            .file_name()
            .into_string()
            .map_err(|_| PdfNativeError::Inventory)?;
        let meta = fs::symlink_metadata(entry.path()).map_err(|_| PdfNativeError::Missing)?;
        if !name_ok(&name)
            || !meta.is_file()
            || !plain(&meta)
            || !folded.insert(name.to_ascii_lowercase())
            || actual.len() >= count
        {
            return Err(PdfNativeError::NonPlain);
        }
        actual.insert(name, entry.path());
    }
    Ok(actual)
}

fn verify(
    root: &Path,
    manifest_pin: &str,
    inventory_pin: &str,
    count: usize,
) -> Result<VerifiedPdfRuntime, PdfNativeError> {
    let mut actual = flat_files(root, count + 2)?;
    let manifest = actual.remove(MANIFEST).ok_or(PdfNativeError::Missing)?;
    let inventory = actual.remove(INVENTORY).ok_or(PdfNativeError::Missing)?;
    let m = read_bounded(&manifest, 65536)?;
    let i = read_bounded(&inventory, 32768)?;
    if digest(&m) != manifest_pin || digest(&i) != inventory_pin {
        return Err(PdfNativeError::Integrity);
    }
    let expected = parse_inventory(&i, count)?;
    if !actual.keys().eq(expected.keys()) {
        return Err(PdfNativeError::Integrity);
    }
    let mut files = BTreeMap::new();
    let mut total = (m.len() + i.len()) as u64;
    for (name, path) in actual {
        let bytes = read_bounded(&path, MAX_FILE)?;
        total += bytes.len() as u64;
        if total > MAX_TOTAL {
            return Err(PdfNativeError::Limit);
        }
        if digest(&bytes) != expected[&name] {
            return Err(PdfNativeError::Integrity);
        }
        files.insert(name, bytes);
    }
    files.insert(MANIFEST.to_owned(), m);
    files.insert(INVENTORY.to_owned(), i);
    Ok(VerifiedPdfRuntime { files })
}

#[cfg(windows)]
mod windows;
#[cfg(windows)]
pub use windows::{extract_windows, NativePdfResult};

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    #[test]
    #[ignore = "only explicit exact public vendor runtime proof"]
    fn exact_published_runtime() {
        assert_eq!(
            std::env::var("NOVA10_PDF_RUNTIME_PIN_QA").unwrap(),
            "fixed-only"
        );
        let path = PathBuf::from(std::env::var("NOVA10_PDF_RUNTIME_PIN_ROOT").unwrap());
        let runtime = VerifiedPdfRuntime::verify(&path).unwrap();
        assert_eq!(runtime.file_count(), FILE_COUNT);
        assert_eq!(digest(&runtime.files[MANIFEST]), PDF_MANIFEST_SHA);
        assert_eq!(digest(&runtime.files[INVENTORY]), PDF_INVENTORY_SHA);
        println!("PDF_RUNTIME_RUST_PIN_PASS");
    }

    #[test]
    fn invalid_names_and_hashes() {
        for name in [
            "../pdf", "C:thing", "CON.txt", "lpt9.dll", "a.", ".hidden", "a/b", "a\\b",
        ] {
            assert!(!name_ok(name));
        }
        assert!(name_ok("_socket.pyd"));
        assert!(is_hash(&"a".repeat(64)));
        assert!(!is_hash(&"A".repeat(64)));
    }

    #[test]
    fn exact_pins_no_extra_and_owned_bytes() {
        let mut nonce = [0u8; 16];
        getrandom::fill(&mut nonce).unwrap();
        let root = std::env::temp_dir().join(format!(
            "nova10-pdf-test-{:032x}",
            u128::from_be_bytes(nonce)
        ));
        fs::create_dir(&root).unwrap();
        let root = fs::canonicalize(root).unwrap();
        struct Cleanup(PathBuf);
        impl Drop for Cleanup {
            fn drop(&mut self) {
                let _ = fs::remove_dir_all(&self.0);
            }
        }
        let _cleanup = Cleanup(root.clone());
        {
            let mut files = BTreeMap::new();
            for name in REQUIRED {
                fs::write(root.join(name), b"fixture").unwrap();
                files.insert(name, digest(b"fixture"));
            }
            let mut rows = String::new();
            for (name, hash) in files {
                rows.push_str(&format!("{hash}\t{name}\n"));
            }
            fs::write(root.join(MANIFEST), b"fixture manifest").unwrap();
            fs::write(root.join(INVENTORY), rows.as_bytes()).unwrap();
            let mp = digest(b"fixture manifest");
            let ip = digest(rows.as_bytes());
            let runtime = verify(&root, &mp, &ip, REQUIRED.len()).unwrap();
            assert_eq!(runtime.file_count(), REQUIRED.len());
            fs::write(root.join("python.exe"), b"changed").unwrap();
            assert_eq!(runtime.files["python.exe"], b"fixture");
            assert!(verify(&root, &mp, &ip, REQUIRED.len()).is_err());
            fs::write(root.join("python.exe"), b"fixture").unwrap();
            File::create_new(root.join("extra"))
                .unwrap()
                .write_all(b"extra")
                .unwrap();
            assert!(verify(&root, &mp, &ip, REQUIRED.len()).is_err());
            fs::remove_file(root.join("extra")).unwrap();
            assert!(verify(&root, &mp, &ip, REQUIRED.len()).is_ok());
            assert!(VerifiedPdfRuntime::verify(&root).is_err());
            let bad = rows.replace("python.exe", "PYTHON314.DLL");
            assert!(parse_inventory(bad.as_bytes(), REQUIRED.len()).is_err());
        }
        fs::remove_dir_all(root).unwrap();
    }
}
