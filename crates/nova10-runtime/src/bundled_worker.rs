// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/bundled_worker.rs
// Amac: Native host-owned bundled worker diagnostic lifecycle
// Modul - Rust
// Version: 0.1.3
// Aciklama: Fixed entrypoint, fresh entropy ve host-driven bounded heartbeat session
// Bagimli Oldugu Katman: Runtime | IPC | OS

//! Diagnostic launcher only. Never grants execution or admits the normal RPC peer.

use crate::{
    child::OwnedChild,
    process_proof::{
        AttemptFailure, ChallengedPipeSession, OwnedPipeOutcome, ProcessProofAttempt,
        MAX_CHALLENGED_HEARTBEATS,
    },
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
    InvalidHeartbeatBudget,
    IncompleteObservation,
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
    heartbeat_count: usize,
) -> Result<OwnedPipeOutcome, BundledWorkerError> {
    drive_bundled_worker_session(registry, root, python, kind, heartbeat_count, |session| {
        for _ in 0..heartbeat_count {
            if session.pulse().is_err() {
                break;
            }
        }
    })
}

/// Drive a fixed bundled diagnostic child after its proof succeeds. The host
/// controls when to call tick and pulse; returning from the driver always
/// finalizes the session and reports explicit cleanup evidence. Returning
/// before all requested pulses is an incomplete observation, not success.
///
/// The callback must be trusted and bounded. There is no independent timer
/// while it is running. Panics unwind through best-effort Drop cleanup.
/// Neither the child, bootstrap key nor registry escapes through this API.
/// This is not the normal RPC transport or an execution-admission mechanism.
// @dev-id NOVA10-RUNTIME-BUNDLED-003
// @purpose Connect the fixed bundled launcher to caller-driven observation.
// @contract One scoped diagnostic session; first proof/pulse failure is retained.
pub fn drive_bundled_worker_session(
    registry: &mut ProofRegistry,
    root: &Path,
    python: &Path,
    kind: BundledWorkerKind,
    heartbeat_count: usize,
    drive: impl FnOnce(&mut ChallengedPipeSession<'_>),
) -> Result<OwnedPipeOutcome, BundledWorkerError> {
    if !(1..=MAX_CHALLENGED_HEARTBEATS).contains(&heartbeat_count) {
        return Err(BundledWorkerError::InvalidHeartbeatBudget);
    }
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
    // Keep both borrowed resources alive until the session has finished.
    let outcome = match attempt.open_challenged_session(key, heartbeat_count) {
        Ok(mut session) => {
            drive(&mut session);
            session.finish()
        }
        Err(outcome) => outcome,
    };
    Ok(outcome)
}

const STARTUP_HEARTBEATS: usize = 3;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct BundledWorkerPreflightError {
    pub worker: BundledWorkerKind,
    pub cause: BundledWorkerError,
}

// @dev-id NOVA10-RUNTIME-BUNDLED-002
// @purpose Qualify both fixed bundled diagnostic entrypoints before application startup.
// @reason A failed native diagnostic must not silently fall back in an opt-in build.
// @contract Diagnostic children are reaped; no normal RPC identity or execution grant.
pub fn preflight_bundled_workers(
    root: &Path,
    python: &Path,
) -> Result<(), BundledWorkerPreflightError> {
    let mut registry = ProofRegistry::new(std::time::Instant::now());
    for worker in [BundledWorkerKind::Goal, BundledWorkerKind::Plugin] {
        let failure = |cause| BundledWorkerPreflightError { worker, cause };
        let outcome = observe_bundled_worker(
            &mut registry, root, python, worker, STARTUP_HEARTBEATS,
        )
        .map_err(failure)?;
        outcome
            .verdict
            .map_err(|error| failure(BundledWorkerError::Attempt(error)))?;
        if outcome.observed_heartbeats != STARTUP_HEARTBEATS
            || outcome.child.is_err()
            || outcome.reader != Some(crate::pipe_observer::ReaderStop::Joined)
        {
            return Err(failure(BundledWorkerError::IncompleteObservation));
        }
    }
    Ok(())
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
    fn invalid_heartbeat_budget_is_rejected_before_spawn() {
        let mut registry = ProofRegistry::new(std::time::Instant::now());
        for count in [0, MAX_CHALLENGED_HEARTBEATS + 1] {
            assert!(matches!(
                observe_bundled_worker(
                    &mut registry, Path::new("."), Path::new("python"),
                    BundledWorkerKind::Goal, count,
                ),
                Err(BundledWorkerError::InvalidHeartbeatBudget)
            ));
        }
    }

    #[test]
    fn invalid_budget_never_invokes_driver() {
        let mut registry = ProofRegistry::new(std::time::Instant::now());
        let result = drive_bundled_worker_session(
            &mut registry,
            Path::new("."),
            Path::new("python"),
            BundledWorkerKind::Goal,
            0,
            |_| panic!("driver must not be invoked before successful proof"),
        );
        assert!(matches!(result, Err(BundledWorkerError::InvalidHeartbeatBudget)));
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
                2,
            ),
            Err(BundledWorkerError::InvalidInterpreter)
        ));
    }
}
