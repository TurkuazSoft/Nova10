// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/bundled_worker.rs
// Amac: Native host-owned bundled worker diagnostic lifecycle
// Modul - Rust
// Version: 0.1.0
// Aciklama: Fixed entrypoint, fresh entropy, owned proof ve heartbeat gozlemi
// Bagimli Oldugu Katman: Runtime | IPC | OS

//! Diagnostic launcher only. Never grants execution or admits the normal RPC peer.

use crate::{
    child::OwnedChild,
    process_proof::{AttemptFailure, OwnedPipeOutcome, ProcessProofAttempt},
};
use nova10_ipc::{
    auth_proof::{LaunchKey, ProofRegistry},
    auth_transcript::AUTH_FIELD_BYTES,
};
use std::{
    io,
    path::{Path, PathBuf},
    process::{Command, Stdio},
    time::Duration,
};
use zeroize::Zeroizing;

const PROBE_ARGUMENT: &str = "--native-proof-diagnostic";
const PROOF_TIMEOUT: Duration = Duration::from_secs(10);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BundledWorkerKind {
    Goal,
    Plugin,
}

impl BundledWorkerKind {
    fn entrypoint(self) -> &'static str {
        match self {
            Self::Goal => "goal_worker.py",
            Self::Plugin => "plugin_worker.py",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BundledWorkerError {
    InvalidRoot,
    InvalidInterpreter,
    InvalidEntrypoint,
    Entropy,
    InvalidKey,
    Spawn(io::ErrorKind),
    Attempt(AttemptFailure),
}

fn resolve_entrypoint(root: &Path, kind: BundledWorkerKind) -> Result<PathBuf, BundledWorkerError> {
    if !root.is_absolute() || !root.is_dir() {
        return Err(BundledWorkerError::InvalidRoot);
    }
    let root = root
        .canonicalize()
        .map_err(|_| BundledWorkerError::InvalidRoot)?;
    let script = root.join(kind.entrypoint());
    if !script.is_file() || script.canonicalize().ok().as_ref() != Some(&script) {
        return Err(BundledWorkerError::InvalidEntrypoint);
    }
    Ok(script)
}

// @dev-id NOVA10-RUNTIME-BUNDLED-001
// @purpose Own the fixed bundled worker diagnostic from spawn to cleanup.
// @reason Production callers must not reconstruct key/command/pipe setup from test code.
// @contract Trusted install root and interpreter only; a diagnostic verdict is never admission.
pub fn observe_bundled_worker(
    registry: &mut ProofRegistry,
    root: &Path,
    python: &Path,
    kind: BundledWorkerKind,
) -> Result<OwnedPipeOutcome, BundledWorkerError> {
    if !python.is_absolute() || !python.is_file() {
        return Err(BundledWorkerError::InvalidInterpreter);
    }
    let script = resolve_entrypoint(root, kind)?;
    let mut session = [0; AUTH_FIELD_BYTES];
    let mut challenge = [0; AUTH_FIELD_BYTES];
    let mut key = Zeroizing::new(vec![0; AUTH_FIELD_BYTES]);
    getrandom::fill(&mut session).map_err(|_| BundledWorkerError::Entropy)?;
    getrandom::fill(&mut challenge).map_err(|_| BundledWorkerError::Entropy)?;
    getrandom::fill(&mut key).map_err(|_| BundledWorkerError::Entropy)?;
    let launch_key = LaunchKey::from_owned(Zeroizing::new(key.to_vec()))
        .map_err(|_| BundledWorkerError::InvalidKey)?;

    // Preserve the selected interpreter path, including virtualenv launchers.
    let mut command = Command::new(python);
    command
        .args(["-E", "-s", "-S", "-B", "-u"])
        .arg(&script)
        .arg(PROBE_ARGUMENT)
        .current_dir(script.parent().ok_or(BundledWorkerError::InvalidRoot)?)
        .env_clear()
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    #[cfg(windows)]
    if let Some(system_root) = std::env::var_os("SystemRoot") {
        command.env("SystemRoot", system_root);
    }
    let child = command
        .spawn()
        .map_err(|error| BundledWorkerError::Spawn(error.kind()))?;
    let mut owned = OwnedChild::adopt(child);
    let attempt = ProcessProofAttempt::begin(
        registry,
        &mut owned,
        session,
        challenge,
        launch_key,
        PROOF_TIMEOUT,
    )
    .map_err(BundledWorkerError::Attempt)?;
    // The result carries both the verdict and direct-child/reader cleanup evidence.
    Ok(attempt.exchange_owned_observation(key))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn relative_install_root_is_rejected() {
        assert_eq!(
            resolve_entrypoint(Path::new("."), BundledWorkerKind::Goal),
            Err(BundledWorkerError::InvalidRoot)
        );
    }

    #[test]
    fn relative_interpreter_is_rejected_before_spawn() {
        let mut registry = ProofRegistry::new(std::time::Instant::now());
        assert!(matches!(
            observe_bundled_worker(
                &mut registry,
                Path::new("."),
                Path::new("python"),
                BundledWorkerKind::Plugin,
            ),
            Err(BundledWorkerError::InvalidInterpreter)
        ));
    }
}
