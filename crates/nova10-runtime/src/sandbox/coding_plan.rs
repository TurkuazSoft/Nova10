// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/sandbox/coding_plan.rs
// Amac: Salt okunur kaynak revizyonunun calistirma istegine baglanmasi
// Modul - Rust | BURAK DEV STANDARD
//! Pure, bounded execution-plan identity. This is not user approval, execution
//! admission, a process launcher, or a substitute for native isolation.
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};

const MAX_FILES: usize = 8;
const MAX_FILE: usize = 16_384;
const MAX_TOTAL: usize = 65_536;
const MAX_PATH: usize = 200;
const DOMAIN: &[u8] = b"nova10.coding-run.readonly-python-wasi.v1";
pub const FUEL_LIMIT: u64 = 1_500_000_000;
pub const LINEAR_MEMORY_BYTES: u64 = 128 * 1024 * 1024;
pub const OUTPUT_BYTES: u64 = 4_096;
pub const DEADLINE_MS: u64 = 45_000;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BindingError {
    Identity,
    FileCount,
    Path,
    Collision,
    Content,
    Limit,
    Entrypoint,
    Changed,
}

#[derive(Clone, Copy)]
pub struct SnapshotFile<'a> {
    pub path: &'a str,
    pub source: &'a [u8],
}

pub struct RunScope<'a> {
    pub conversation: &'a str,
    pub revision: &'a str,
    pub manifest_sha256: &'a str,
    pub entrypoint: &'a str,
    pub runtime_sha256: &'a str,
    pub adapter_sha256: &'a str,
}

/// The digest binds exact bytes, runtime and immutable revision to the single
/// constrained policy. Nothing in this type grants an execution capability.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct RunBinding([u8; 32]);

impl RunBinding {
    pub fn digest_bytes(&self) -> [u8; 32] {
        self.0
    }

    /// Non-secret equality check of plan identity, not user authentication.
    pub fn require_same(&self, current: &Self) -> Result<(), BindingError> {
        if self == current {
            Ok(())
        } else {
            Err(BindingError::Changed)
        }
    }
}

/// In-memory one-shot binding check. The caller must already authenticate the
/// owner's affirmative confirmation; this type cannot grant OS execution.
#[derive(Debug)]
pub struct ConfirmedRun {
    pending: Option<RunBinding>,
    issued: std::time::Instant,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ConfirmationError {
    Changed,
    Expired,
    Consumed,
}

impl ConfirmedRun {
    pub const VALID_FOR: std::time::Duration = std::time::Duration::from_secs(120);

    /// Bind a trusted owner confirmation digest to the current preview.
    pub fn issue(
        preview: RunBinding,
        owner_confirmed_digest: [u8; 32],
        now: std::time::Instant,
    ) -> Result<Self, ConfirmationError> {
        if preview.digest_bytes() != owner_confirmed_digest {
            return Err(ConfirmationError::Changed);
        }
        Ok(Self {
            pending: Some(preview),
            issued: now,
        })
    }

    /// Reject malformed requests without leaving a reusable approval.
    #[cfg(feature = "coding-wasi")]
    pub(crate) fn discard(&mut self) {
        self.pending = None;
    }

    /// A stale, expired, changed or successful attempt consumes the permit.
    /// No wall-clock value, guest message or model output can extend it.
    pub fn consume(
        &mut self,
        current: RunBinding,
        now: std::time::Instant,
    ) -> Result<(), ConfirmationError> {
        let approved = self.pending.take().ok_or(ConfirmationError::Consumed)?;
        if now
            .checked_duration_since(self.issued)
            .is_none_or(|elapsed| elapsed >= Self::VALID_FOR)
        {
            return Err(ConfirmationError::Expired);
        }
        approved
            .require_same(&current)
            .map_err(|_| ConfirmationError::Changed)
    }
}

fn id_ok(id: &str) -> bool {
    id.len() == 32
        && id
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
}

fn hex_ok(value: &str, len: usize) -> bool {
    value.len() == len
        && value
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn component_ok(component: &str) -> bool {
    !component.is_empty()
        && component.len() <= 64
        && component
            .as_bytes()
            .first()
            .is_some_and(|b| b.is_ascii_alphanumeric() || *b == b'_')
        && component
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
}

fn reserved(component: &str) -> bool {
    let name = component
        .split('.')
        .next()
        .unwrap_or_default()
        .to_ascii_uppercase();
    matches!(name.as_str(), "CON" | "PRN" | "AUX" | "NUL")
        || (name.len() == 4
            && (name.starts_with("COM") || name.starts_with("LPT"))
            && name.as_bytes()[3].is_ascii_digit())
}

fn valid_path(path: &str) -> bool {
    if path.is_empty() || path.len() > MAX_PATH {
        return false;
    }
    let components: Vec<_> = path.split('/').collect();
    if components.len() > 4 || components.iter().any(|p| reserved(p)) {
        return false;
    }
    let (last, dirs) = match components.split_last() {
        Some(parts) => parts,
        None => return false,
    };
    if !dirs.iter().all(|p| component_ok(p)) {
        return false;
    }
    let Some((stem, extension)) = last.rsplit_once('.') else {
        return false;
    };
    component_ok(stem)
        && matches!(
            extension.to_ascii_lowercase().as_str(),
            "py" | "json"
                | "txt"
                | "md"
                | "html"
                | "css"
                | "js"
                | "ts"
                | "ps1"
                | "sh"
                | "rs"
                | "c"
                | "cpp"
                | "java"
                | "sql"
                | "php"
                | "toml"
                | "yaml"
                | "yml"
        )
}

fn validated_source(source: &[u8]) -> bool {
    std::str::from_utf8(source).is_ok_and(|value| {
        value
            .chars()
            .all(|ch| (ch as u32) >= 32 || matches!(ch, '\r' | '\n' | '\t'))
    })
}

fn field(hash: &mut Sha256, bytes: &[u8]) {
    hash.update((bytes.len() as u64).to_be_bytes());
    hash.update(bytes);
}

/// Bind an independently checked immutable snapshot, without opening a file.
/// Caller must be a trusted workspace adapter; the manifest digest alone does
/// not attest file provenance. An actual one-use owner permit and native
/// adapter qualification are separate, deliberately absent here.
pub fn bind(scope: &RunScope<'_>, files: &[SnapshotFile<'_>]) -> Result<RunBinding, BindingError> {
    if !id_ok(scope.conversation)
        || !hex_ok(scope.revision, 32)
        || !hex_ok(scope.manifest_sha256, 64)
        || !hex_ok(scope.runtime_sha256, 64)
        || !hex_ok(scope.adapter_sha256, 64)
    {
        return Err(BindingError::Identity);
    }
    if files.is_empty() || files.len() > MAX_FILES {
        return Err(BindingError::FileCount);
    }
    if !valid_path(scope.entrypoint) || !scope.entrypoint.to_ascii_lowercase().ends_with(".py") {
        return Err(BindingError::Entrypoint);
    }

    let mut ordered = BTreeMap::new();
    let mut prefixes = BTreeMap::<String, String>::new();
    let mut file_names = BTreeSet::<String>::new();
    let mut directory_names = BTreeSet::<String>::new();
    let mut bytes = 0;
    for item in files {
        if !valid_path(item.path) {
            return Err(BindingError::Path);
        }
        if item.source.len() > MAX_FILE {
            return Err(BindingError::Limit);
        }
        bytes += item.source.len();
        if bytes > MAX_TOTAL {
            return Err(BindingError::Limit);
        }
        if !validated_source(item.source) {
            return Err(BindingError::Content);
        }
        if ordered.insert(item.path, item.source).is_some() {
            return Err(BindingError::Collision);
        }
        let mut prefix = String::new();
        let parts: Vec<_> = item.path.split('/').collect();
        for (index, part) in parts.iter().enumerate() {
            if index > 0 {
                prefix.push('/');
            }
            prefix.push_str(part);
            let folded = prefix.to_ascii_lowercase();
            if let Some(previous) = prefixes.insert(folded.clone(), prefix.clone()) {
                if previous != prefix {
                    return Err(BindingError::Collision);
                }
            }
            if index + 1 == parts.len() {
                file_names.insert(folded);
            } else {
                directory_names.insert(folded);
            }
        }
    }
    if !file_names.is_disjoint(&directory_names) {
        return Err(BindingError::Collision);
    }
    if ordered
        .get(scope.entrypoint)
        .is_none_or(|source| source.is_empty())
    {
        return Err(BindingError::Entrypoint);
    }

    let mut hash = Sha256::new();
    for value in [
        DOMAIN,
        scope.conversation.as_bytes(),
        scope.revision.as_bytes(),
        scope.manifest_sha256.as_bytes(),
        scope.entrypoint.as_bytes(),
        scope.runtime_sha256.as_bytes(),
        scope.adapter_sha256.as_bytes(),
    ] {
        field(&mut hash, value);
    }
    for cap in [FUEL_LIMIT, LINEAR_MEMORY_BYTES, OUTPUT_BYTES, DEADLINE_MS] {
        field(&mut hash, &cap.to_be_bytes());
    }
    field(
        &mut hash,
        b"readonly;no-network;no-host-launch;explicit-save",
    );
    field(&mut hash, &(ordered.len() as u64).to_be_bytes());
    for (path, source) in ordered {
        field(&mut hash, path.as_bytes());
        field(&mut hash, source);
    }
    Ok(RunBinding(hash.finalize().into()))
}

#[cfg(test)]
mod tests {
    use super::*;

    const ID: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const SHA: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const OTHER_SHA: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";

    fn scope() -> RunScope<'static> {
        RunScope {
            conversation: ID,
            revision: ID,
            manifest_sha256: SHA,
            entrypoint: "src/main.py",
            runtime_sha256: SHA,
            adapter_sha256: SHA,
        }
    }

    fn file<'a>(path: &'a str, source: &'static [u8]) -> SnapshotFile<'a> {
        SnapshotFile { path, source }
    }

    #[test]
    fn exact_bytes_and_order() {
        let a = file("src/main.py", b"print(1)\n");
        let b = file("data.txt", b"example");
        let plan = bind(&scope(), &[a, b]).unwrap();
        assert_eq!(plan, bind(&scope(), &[b, a]).unwrap());
        let changed = bind(&scope(), &[file("src/main.py", b"print(2)\n"), b]).unwrap();
        assert_eq!(plan.require_same(&changed), Err(BindingError::Changed));
        assert_eq!(plan.require_same(&plan), Ok(()));
        assert_eq!(
            plan.digest_bytes(),
            [
                0xf6, 0xa3, 0x74, 0xe4, 0x3f, 0x1d, 0xd9, 0x4c, 0x93, 0x3c, 0x58, 0xbb, 0x32, 0xcd,
                0xce, 0x1d, 0xee, 0x18, 0xe1, 0x0c, 0x1f, 0xe4, 0xb2, 0xbc, 0xa5, 0x15, 0x0e, 0xb6,
                0xd9, 0x61, 0x44, 0x86
            ]
        );
    }

    #[test]
    fn runtime_manifest_and_adapter_changes_invalidate() {
        let a = file("src/main.py", b"pass\n");
        let plan = bind(&scope(), &[a]).unwrap();
        for other in [
            RunScope {
                runtime_sha256: OTHER_SHA,
                ..scope()
            },
            RunScope {
                adapter_sha256: OTHER_SHA,
                ..scope()
            },
            RunScope {
                manifest_sha256: OTHER_SHA,
                ..scope()
            },
            RunScope {
                conversation: "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
                ..scope()
            },
        ] {
            assert_ne!(plan, bind(&other, &[a]).unwrap());
        }
    }

    #[test]
    fn selected_entrypoint_and_revision_are_bound() {
        let a = file("src/main.py", b"pass");
        let b = file("another.py", b"pass");
        let original = bind(&scope(), &[a, b]).unwrap();
        let different_entry = RunScope {
            entrypoint: "another.py",
            ..scope()
        };
        assert_ne!(original, bind(&different_entry, &[a, b]).unwrap());
        let different_revision = RunScope {
            revision: "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            ..scope()
        };
        assert_ne!(original, bind(&different_revision, &[a, b]).unwrap());
    }

    #[test]
    fn invalid_paths_and_missing_entrypoint() {
        for path in [
            "../bad.py",
            "/bad.py",
            "C:/bad.py",
            "a\\bad.py",
            "src/CON.py",
            "src/a..py",
            "src//a.py",
            "a/b/c/d/e.py",
        ] {
            assert_eq!(bind(&scope(), &[file(path, b"x")]), Err(BindingError::Path));
        }
        assert_eq!(
            bind(&scope(), &[file("src/other.py", b"x")]),
            Err(BindingError::Entrypoint)
        );
    }

    #[test]
    fn rejects_duplicates_case_collisions_and_oversize() {
        let a = file("src/main.py", b"pass");
        assert_eq!(bind(&scope(), &[a, a]), Err(BindingError::Collision));
        assert_eq!(
            bind(&scope(), &[a, file("SRC/data.json", b"{}")]),
            Err(BindingError::Collision)
        );
        assert_eq!(
            bind(&scope(), &[a, file("src/raw.txt", b"\0")]),
            Err(BindingError::Content)
        );
        let large = vec![b'x'; MAX_FILE + 1];
        assert_eq!(
            bind(
                &scope(),
                &[SnapshotFile {
                    path: "src/main.py",
                    source: &large
                }]
            ),
            Err(BindingError::Limit)
        );
    }
    #[test]
    fn one_shot_confirmation_is_bound_and_expires() {
        use std::time::{Duration, Instant};
        let original = bind(&scope(), &[file("src/main.py", b"pass")]).unwrap();
        let changed = bind(&scope(), &[file("src/main.py", b"x=1")]).unwrap();
        let start = Instant::now();
        assert!(matches!(
            ConfirmedRun::issue(original, changed.digest_bytes(), start),
            Err(ConfirmationError::Changed)
        ));
        let mut stale = ConfirmedRun::issue(original, original.digest_bytes(), start).unwrap();
        assert_eq!(
            stale.consume(changed, start),
            Err(ConfirmationError::Changed)
        );
        assert_eq!(
            stale.consume(original, start),
            Err(ConfirmationError::Consumed)
        );
        let mut expired = ConfirmedRun::issue(original, original.digest_bytes(), start).unwrap();
        assert_eq!(
            expired.consume(original, start + ConfirmedRun::VALID_FOR),
            Err(ConfirmationError::Expired)
        );
        let mut valid = ConfirmedRun::issue(original, original.digest_bytes(), start).unwrap();
        assert_eq!(
            valid.consume(original, start + Duration::from_secs(1)),
            Ok(())
        );
        assert_eq!(
            valid.consume(original, start + Duration::from_secs(2)),
            Err(ConfirmationError::Consumed)
        );
    }
}
