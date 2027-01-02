// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/sandbox/coding_runtime.rs
// Amac: Portable coding runtime sabit derleme kimligi ve byte butunlugu
// Modul - Rust | BURAK DEV STANDARD
//! Native runtime prerequisite only. A verified candidate is not an approval
//! or a distribution grant. No path or digest from a model or browser is used.

use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs::{self, File, Metadata},
    io::Read,
    path::{Path, PathBuf},
};

const MANIFEST: &str = "runtime-manifest.json";
const INVENTORY: &str = "runtime-inventory.tsv";
const MAX_FILE: u64 = 64 * 1024 * 1024;
const MAX_TOTAL: u64 = 256 * 1024 * 1024;
const MAX_ENTRIES: usize = 1100;
const MAX_PATH: usize = 360;
#[cfg(windows)]
const EXE: &str = "fixed-wasi-probe.exe";
#[cfg(target_os = "linux")]
const EXE: &str = "fixed-wasi-probe";
#[cfg(windows)]
const LIB: &str = "wasmtime.dll";
#[cfg(target_os = "linux")]
const LIB: &str = "libwasmtime.so";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RuntimeError {
    Unpinned,
    Missing,
    NonPlain,
    InvalidInventory,
    Mismatch,
    Limit,
}

#[derive(Debug)]
pub struct VerifiedRuntime {
    manifest_sha256: String,
    inventory_sha256: String,
    adapter_sha256: String,
    // Own exact verified bytes. Subsequent staging must use these bytes,
    // never reopen untrusted installation paths after verification.
    files: BTreeMap<String, Vec<u8>>,
}

impl VerifiedRuntime {
    pub fn manifest_sha256(&self) -> &str {
        &self.manifest_sha256
    }

    pub fn inventory_sha256(&self) -> &str {
        &self.inventory_sha256
    }

    pub fn adapter_sha256(&self) -> &str {
        &self.adapter_sha256
    }

    pub fn file_count(&self) -> usize {
        self.files.len()
    }

    pub(crate) fn payload_files(&self) -> impl Iterator<Item = (&str, &[u8])> {
        self.files
            .iter()
            .map(|(name, bytes)| (name.as_str(), bytes.as_slice()))
    }

    pub fn file(&self, relative: &str) -> Option<&[u8]> {
        self.files.get(relative).map(Vec::as_slice)
    }
}

fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

fn valid_hash(hash: &str) -> bool {
    hash.len() == 64
        && hash
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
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
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::fs::MetadataExt;
        if info.is_file() && info.nlink() != 1 {
            return false;
        }
    }
    info.is_file() || info.is_dir()
}

fn relative_ok(path: &str) -> bool {
    (path == EXE
        || path == LIB
        || path.starts_with("fixture/runtime/")
        || path.starts_with("licenses/"))
        && path.len() <= MAX_PATH
        && path.split('/').all(|p| {
            let stem = p.split('.').next().unwrap_or("").to_ascii_uppercase();
            !p.is_empty()
                && p != "."
                && p != ".."
                && !p.ends_with(['.', ' '])
                && p.bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"_-.+ ".contains(&b))
                && !matches!(
                    stem.as_str(),
                    "CON"
                        | "PRN"
                        | "AUX"
                        | "NUL"
                        | "COM1"
                        | "COM2"
                        | "COM3"
                        | "COM4"
                        | "COM5"
                        | "COM6"
                        | "COM7"
                        | "COM8"
                        | "COM9"
                        | "LPT1"
                        | "LPT2"
                        | "LPT3"
                        | "LPT4"
                        | "LPT5"
                        | "LPT6"
                        | "LPT7"
                        | "LPT8"
                        | "LPT9"
                )
        })
}

fn read_bounded(path: &Path, cap: u64) -> Result<Vec<u8>, RuntimeError> {
    let info = fs::symlink_metadata(path).map_err(|_| RuntimeError::Missing)?;
    if !plain(&info) || !info.is_file() {
        return Err(RuntimeError::NonPlain);
    }
    if info.len() > cap {
        return Err(RuntimeError::Limit);
    }
    let file = File::open(path).map_err(|_| RuntimeError::Missing)?;
    let mut bytes = Vec::new();
    file.take(cap + 1)
        .read_to_end(&mut bytes)
        .map_err(|_| RuntimeError::Missing)?;
    if bytes.len() as u64 != info.len() {
        return Err(RuntimeError::Mismatch);
    }
    Ok(bytes)
}

fn parse_inventory(raw: &[u8]) -> Result<BTreeMap<String, String>, RuntimeError> {
    let rows = std::str::from_utf8(raw).map_err(|_| RuntimeError::InvalidInventory)?;
    if !rows.is_ascii() || !rows.ends_with('\n') || rows.contains('\r') {
        return Err(RuntimeError::InvalidInventory);
    }
    let mut result = BTreeMap::new();
    let mut folded = BTreeSet::new();
    let mut previous = "";
    for line in rows.split_terminator('\n') {
        let (hash, path) = line
            .split_once('\t')
            .ok_or(RuntimeError::InvalidInventory)?;
        if !valid_hash(hash)
            || !relative_ok(path)
            || path <= previous
            || !folded.insert(path.to_ascii_lowercase())
            || result.len() >= MAX_ENTRIES
        {
            return Err(RuntimeError::InvalidInventory);
        }
        previous = path;
        result.insert(path.to_string(), hash.to_string());
    }
    for required in [
        EXE,
        LIB,
        "fixture/runtime/python.wasm",
        "fixture/runtime/lib/python314.zip",
        "licenses/LICENSE.cpython",
        "licenses/LICENSE.wasmtime",
    ] {
        if !result.contains_key(required) {
            return Err(RuntimeError::InvalidInventory);
        }
    }
    Ok(result)
}

fn walk(
    root: &Path,
    dir: &Path,
    allowed_dirs: &BTreeSet<String>,
    actual: &mut BTreeMap<String, PathBuf>,
) -> Result<(), RuntimeError> {
    let info = fs::symlink_metadata(dir).map_err(|_| RuntimeError::Missing)?;
    if !plain(&info) || !info.is_dir() {
        return Err(RuntimeError::NonPlain);
    }
    for child in fs::read_dir(dir).map_err(|_| RuntimeError::Missing)? {
        let path = child.map_err(|_| RuntimeError::Missing)?.path();
        let info = fs::symlink_metadata(&path).map_err(|_| RuntimeError::Missing)?;
        if !plain(&info) {
            return Err(RuntimeError::NonPlain);
        }
        let name = path
            .strip_prefix(root)
            .map_err(|_| RuntimeError::Mismatch)?
            .components()
            .map(|c| c.as_os_str().to_str().ok_or(RuntimeError::InvalidInventory))
            .collect::<Result<Vec<_>, _>>()?
            .join("/");
        if info.is_dir() {
            if !allowed_dirs.contains(&name) {
                return Err(RuntimeError::Mismatch);
            }
            walk(root, &path, allowed_dirs, actual)?;
        } else if actual.len() >= MAX_ENTRIES + 2 || actual.insert(name, path).is_some() {
            return Err(RuntimeError::Limit);
        }
    }
    Ok(())
}

/// Verify exact stage tree against already-owned bytes and synthetic controls.
pub(crate) fn verify_stage(
    root: &Path,
    expected: &BTreeMap<&str, &[u8]>,
) -> Result<(), RuntimeError> {
    let mut allowed_dirs = BTreeSet::new();
    for name in expected.keys() {
        let mut parent = *name;
        while let Some((prefix, _)) = parent.rsplit_once('/') {
            allowed_dirs.insert(prefix.to_string());
            parent = prefix;
        }
    }
    let mut actual = BTreeMap::new();
    walk(root, root, &allowed_dirs, &mut actual)?;
    if !actual
        .keys()
        .map(String::as_str)
        .eq(expected.keys().copied())
    {
        return Err(RuntimeError::Mismatch);
    }
    for (name, path) in actual {
        if read_bounded(&path, expected[name.as_str()].len() as u64)? != expected[name.as_str()] {
            return Err(RuntimeError::Mismatch);
        }
    }
    Ok(())
}

fn verify(
    root: &Path,
    manifest_pin: &str,
    inventory_pin: &str,
) -> Result<VerifiedRuntime, RuntimeError> {
    if !valid_hash(manifest_pin) || !valid_hash(inventory_pin) {
        return Err(RuntimeError::Unpinned);
    }
    let info = fs::symlink_metadata(root).map_err(|_| RuntimeError::Missing)?;
    if !plain(&info) || !info.is_dir() {
        return Err(RuntimeError::NonPlain);
    }
    let manifest = read_bounded(&root.join(MANIFEST), 256 * 1024)?;
    let inventory = read_bounded(&root.join(INVENTORY), 256 * 1024)?;
    if digest(&manifest) != manifest_pin || digest(&inventory) != inventory_pin {
        return Err(RuntimeError::Mismatch);
    }
    let expected = parse_inventory(&inventory)?;
    let mut allowed_dirs = BTreeSet::new();
    for name in expected.keys() {
        let mut parent = name.as_str();
        while let Some((prefix, _)) = parent.rsplit_once('/') {
            allowed_dirs.insert(prefix.to_string());
            parent = prefix;
        }
    }
    let mut actual = BTreeMap::new();
    walk(root, root, &allowed_dirs, &mut actual)?;
    if actual.len() != expected.len() + 2
        || actual.remove(MANIFEST).is_none()
        || actual.remove(INVENTORY).is_none()
        || !actual.keys().eq(expected.keys())
    {
        return Err(RuntimeError::Mismatch);
    }
    let mut files = BTreeMap::new();
    let mut total = 0;
    for (name, path) in actual {
        let data = read_bounded(&path, MAX_FILE)?;
        total += data.len() as u64;
        if total > MAX_TOTAL {
            return Err(RuntimeError::Limit);
        }
        if digest(&data) != expected[&name] {
            return Err(RuntimeError::Mismatch);
        }
        files.insert(name, data);
    }
    let adapter_sha256 = digest(
        format!(
            "nova10.fixed-wasi-adapter.v1\n{}\n{}",
            expected[EXE], expected[LIB]
        )
        .as_bytes(),
    );
    Ok(VerifiedRuntime {
        manifest_sha256: manifest_pin.to_string(),
        inventory_sha256: inventory_pin.to_string(),
        adapter_sha256,
        files,
    })
}

/// Only the running executable's fixed portable sibling is examined. Both
/// SHA-256 pins are compile-time constants generated by the trusted packager.
/// Missing pins mean unavailable, not a fallback to PATH or user-supplied SHA.
pub fn verify_installed_candidate() -> Result<VerifiedRuntime, RuntimeError> {
    let manifest =
        option_env!("NOVA10_CODING_RUNTIME_MANIFEST_SHA256").ok_or(RuntimeError::Unpinned)?;
    let inventory =
        option_env!("NOVA10_CODING_RUNTIME_INVENTORY_SHA256").ok_or(RuntimeError::Unpinned)?;
    let exe = std::env::current_exe().map_err(|_| RuntimeError::Missing)?;
    let parent = exe.parent().ok_or(RuntimeError::Missing)?;
    let runtime = parent.join("runtime");
    let info = fs::symlink_metadata(&runtime).map_err(|_| RuntimeError::Missing)?;
    if !plain(&info) || !info.is_dir() {
        return Err(RuntimeError::NonPlain);
    }
    verify(&runtime.join("coding-wasi"), manifest, inventory)
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Fixture(PathBuf);
    impl Drop for Fixture {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }
    fn fixture() -> (Fixture, String, String) {
        let mut random = [0; 16];
        getrandom::fill(&mut random).unwrap();
        let root = std::env::temp_dir().join(format!(
            "nova10-runtime-unit-{:032x}",
            u128::from_be_bytes(random)
        ));
        fs::create_dir(&root).unwrap();
        let mut rows = BTreeMap::new();
        for name in [
            EXE,
            LIB,
            "fixture/runtime/python.wasm",
            "fixture/runtime/lib/python314.zip",
            "licenses/LICENSE.cpython",
            "licenses/LICENSE.wasmtime",
        ] {
            let path = root.join(name);
            fs::create_dir_all(path.parent().unwrap()).unwrap();
            fs::write(path, name).unwrap();
            rows.insert(name, digest(name.as_bytes()));
        }
        use std::fmt::Write;
        let mut inventory = String::new();
        for (name, hash) in &rows {
            writeln!(&mut inventory, "{hash}\t{name}").unwrap();
        }
        let manifest = b"test exact candidate\n";
        fs::write(root.join(MANIFEST), manifest).unwrap();
        fs::write(root.join(INVENTORY), &inventory).unwrap();
        (
            Fixture(root),
            digest(manifest),
            digest(inventory.as_bytes()),
        )
    }
    #[test]
    fn exact_owned_bytes_and_tampering() {
        let (root, manifest, inventory) = fixture();
        let verified = verify(&root.0, &manifest, &inventory).unwrap();
        assert_eq!(verified.file_count(), 6);
        assert_eq!(verified.file(EXE), Some(EXE.as_bytes()));
        fs::write(root.0.join(EXE), "tampered").unwrap();
        assert_eq!(verified.file(EXE), Some(EXE.as_bytes()));
        assert_eq!(
            verify(&root.0, &manifest, &inventory).unwrap_err(),
            RuntimeError::Mismatch
        );
    }
    #[test]
    fn rejects_unpinned_altered_manifest_extra_file_and_directory() {
        let (root, manifest, inventory) = fixture();
        assert_eq!(
            verify(&root.0, "", &inventory).unwrap_err(),
            RuntimeError::Unpinned
        );
        assert_eq!(
            verify(&root.0, &"0".repeat(64), &inventory).unwrap_err(),
            RuntimeError::Mismatch
        );
        fs::write(root.0.join("extra"), "extra").unwrap();
        assert_eq!(
            verify(&root.0, &manifest, &inventory).unwrap_err(),
            RuntimeError::Mismatch
        );
        fs::remove_file(root.0.join("extra")).unwrap();
        fs::create_dir(root.0.join("extra")).unwrap();
        assert_eq!(
            verify(&root.0, &manifest, &inventory).unwrap_err(),
            RuntimeError::Mismatch
        );
    }
    #[cfg(target_os = "linux")]
    #[test]
    fn denies_symlinks_and_hardlinks() {
        let (root, manifest, inventory) = fixture();
        let file = root.0.join(EXE);
        let copy = root.0.join("licenses/copy");
        fs::hard_link(&file, &copy).unwrap();
        assert_eq!(
            verify(&root.0, &manifest, &inventory).unwrap_err(),
            RuntimeError::NonPlain
        );
        fs::remove_file(copy).unwrap();
        fs::remove_file(&file).unwrap();
        std::os::unix::fs::symlink(root.0.join(LIB), &file).unwrap();
        assert_eq!(
            verify(&root.0, &manifest, &inventory).unwrap_err(),
            RuntimeError::NonPlain
        );
    }
}
