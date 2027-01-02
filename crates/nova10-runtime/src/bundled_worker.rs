// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/bundled_worker.rs
// Amac: Native host-owned bundled worker diagnostic lifecycle
// Modul - Rust
// Version: 0.1.8
// Aciklama: Fixed entrypoint ve host-owned bounded worker session set
// Bagimli Oldugu Katman: Runtime | IPC | OS

//! Diagnostic and normal observation launchers. Neither grants execution or admits the normal RPC peer.

use crate::{
    child::OwnedChild,
    identity::{self, IdentityError},
    process_proof::{
        AttemptFailure, ChallengedPipeSession, OwnedPipeOutcome, ProcessProofAttempt,
        MAX_CHALLENGED_HEARTBEATS,
    },
};
use nova10_ipc::{
    auth_proof::{LaunchKey, ProofRegistry},
    auth_transcript::AUTH_FIELD_BYTES,
    message_integrity::{IntegrityError, RuntimeIntegrity},
};
use std::{
    io::{self, Read, Write},
    path::{Path, PathBuf},
    process::{ChildStdin, ChildStdout, Command, ExitStatus, Stdio},
    sync::mpsc,
    thread,
    time::{Duration, Instant},
};
use zeroize::Zeroizing;

const PROBE_ARGUMENT: &str = "--native-proof-diagnostic";
const STARTUP_ARGUMENT: &str = "--native-observation-startup";
const PROOF_TIMEOUT: Duration = Duration::from_secs(10);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BundledWorkerKind {
    Goal,
    Plugin,
}

impl BundledWorkerKind {
    fn slot(self) -> usize {
        match self {
            Self::Goal => 0,
            Self::Plugin => 1,
        }
    }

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
    SessionAlreadyStarted,
    SessionNotOpen,
    Spawn(io::ErrorKind),
    Attempt(AttemptFailure),
}

/// Setup failure or proof failure with explicit cleanup evidence.
#[derive(Debug)]
pub enum BundledWorkerSessionError {
    Setup(BundledWorkerError),
    Proof(OwnedPipeOutcome),
}

impl From<BundledWorkerError> for BundledWorkerSessionError {
    fn from(error: BundledWorkerError) -> Self {
        Self::Setup(error)
    }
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

const PARENT_LIFETIME_ENV: &str = "NOVA10_WORKER_PARENT_LIFETIME_PIPE";
const WORKER_STOP_GRACE: Duration = Duration::from_secs(5);
const WORKER_POLL_INTERVAL: Duration = Duration::from_millis(20);
const RUNTIME_PULSE_INTERVAL: Duration = Duration::from_secs(2);
const RUNTIME_PULSE_TIMEOUT: Duration = Duration::from_secs(5);

#[derive(Debug)]
pub enum ObservationWorkerError {
    Setup(BundledWorkerError),
    ParentLifetimeModeMissing,
    StartupProof(AttemptFailure),
    Monitor {
        error: io::ErrorKind,
        cleanup: Option<io::ErrorKind>,
    },
    Wait {
        error: io::ErrorKind,
        cleanup: Option<io::ErrorKind>,
    },
    ParentStopTimeout {
        cleanup: Option<io::ErrorKind>,
    },
    RuntimePulse {
        cause: RuntimePulseFailure,
        cleanup: Option<io::ErrorKind>,
    },
}

#[derive(Debug)]
pub enum RuntimePulseFailure {
    Entropy,
    Integrity(IntegrityError),
    Io(io::ErrorKind),
    Identity(IdentityError),
    Timeout,
    Disconnected,
}

struct RuntimePulsePipe {
    send: mpsc::SyncSender<()>,
    replies: mpsc::Receiver<Result<(), RuntimePulseFailure>>,
}

impl RuntimePulsePipe {
    // @dev-id NOVA10-RUNTIME-PULSE-001
    // @purpose Keep blocking pipe IO off the native custody loop.
    // @contract One outstanding request; owner enforces deadline and cleanup.
    fn start(
        mut input: ChildStdin,
        mut output: ChildStdout,
        mut peer: RuntimeIntegrity,
    ) -> io::Result<Self> {
        let (send, requests) = mpsc::sync_channel::<()>(1);
        let (results, replies) = mpsc::channel();
        thread::Builder::new()
            .name("nova10-runtime-pulse".into())
            .spawn(move || {
                while requests.recv().is_ok() {
                    let result = (|| {
                        let mut nonce = [0; AUTH_FIELD_BYTES];
                        getrandom::fill(&mut nonce).map_err(|_| RuntimePulseFailure::Entropy)?;
                        let packet = peer
                            .challenge(nonce)
                            .map_err(RuntimePulseFailure::Integrity)?;
                        input
                            .write_all(&packet)
                            .and_then(|()| input.flush())
                            .map_err(|error| RuntimePulseFailure::Io(error.kind()))?;
                        let mut reply = [0; AUTH_FIELD_BYTES];
                        output
                            .read_exact(&mut reply)
                            .map_err(|error| RuntimePulseFailure::Io(error.kind()))?;
                        peer.verify_reply(&reply)
                            .map_err(RuntimePulseFailure::Integrity)
                    })();
                    let failed = result.is_err();
                    if results.send(result).is_err() || failed {
                        break;
                    }
                }
                // EOF requests normal worker shutdown. A blocked read is bounded
                // by the owning supervisor, which can terminate the original child.
            })?;
        Ok(Self { send, replies })
    }
}

fn cleanup_observation_child(child: &mut OwnedChild) -> Option<io::ErrorKind> {
    child.terminate_and_reap().err().map(|error| error.kind())
}

// @dev-id NOVA10-RUNTIME-BUNDLED-006
// @purpose Own the real bundled observation child until it exits.
// @reason Preserve the existing TCP worker and durable Python lifecycle while
// moving direct process custody to the native launcher.
// @contract Fixed entrypoint; no task RPC, capability, sandbox or authentication
// grant. Original pipes carry fixed MAC liveness only, no arbitrary input.
pub fn supervise_observation_worker(
    root: &Path,
    python: &Path,
    kind: BundledWorkerKind,
) -> Result<ExitStatus, ObservationWorkerError> {
    if std::env::var(PARENT_LIFETIME_ENV).as_deref() != Ok("1") {
        return Err(ObservationWorkerError::ParentLifetimeModeMissing);
    }
    if !python.is_absolute() || !python.is_file() {
        return Err(ObservationWorkerError::Setup(
            BundledWorkerError::InvalidInterpreter,
        ));
    }
    let script = resolve_entrypoint(root, kind).map_err(ObservationWorkerError::Setup)?;
    let mut session = [0; AUTH_FIELD_BYTES];
    let mut challenge = [0; AUTH_FIELD_BYTES];
    let mut key = Zeroizing::new(vec![0; AUTH_FIELD_BYTES]);
    for field in [&mut session[..], &mut challenge[..], key.as_mut_slice()] {
        getrandom::fill(field)
            .map_err(|_| ObservationWorkerError::Setup(BundledWorkerError::Entropy))?;
    }
    let launch_key = LaunchKey::from_owned(Zeroizing::new(key.to_vec()))
        .map_err(|_| ObservationWorkerError::Setup(BundledWorkerError::InvalidKey))?;
    // Preserve the normal interpreter environment. Proof travels on the same
    // child's original pipes, before it imports the observation server.
    let child = Command::new(python)
        .args(["-E", "-s", "-B", "-u"])
        .arg(&script)
        .arg(STARTUP_ARGUMENT)
        .current_dir(script.parent().ok_or(ObservationWorkerError::Setup(
            BundledWorkerError::InvalidRoot,
        ))?)
        .env(PARENT_LIFETIME_ENV, "1")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit())
        .spawn()
        .map_err(|error| ObservationWorkerError::Setup(BundledWorkerError::Spawn(error.kind())))?;
    let mut child = OwnedChild::adopt(child);
    let mut registry = ProofRegistry::new(Instant::now());
    let attempt = ProcessProofAttempt::begin(
        &mut registry,
        &mut child,
        session,
        challenge,
        launch_key,
        PROOF_TIMEOUT,
    )
    .map_err(ObservationWorkerError::StartupProof)?;
    let (input, output, peer, snapshot) = attempt
        .confirm_startup(key)
        .map_err(ObservationWorkerError::StartupProof)?;
    let mut pulse = Some(
        RuntimePulsePipe::start(input, output, peer).map_err(|error| {
            ObservationWorkerError::RuntimePulse {
                cause: RuntimePulseFailure::Io(error.kind()),
                cleanup: cleanup_observation_child(&mut child),
            }
        })?,
    );

    let (notify, parent_loss) = mpsc::channel();
    // A single blocking read belongs to this short-lived launcher process.
    // On normal worker exit the launcher exits even if the parent pipe is open.
    if let Err(error) = thread::Builder::new()
        .name("nova10-worker-parent-lifetime".into())
        .spawn(move || {
            let _ = io::stdin().lock().read(&mut [0_u8; 1]);
            let _ = notify.send(());
        })
    {
        drop(pulse.take());
        return Err(ObservationWorkerError::Monitor {
            error: error.kind(),
            cleanup: cleanup_observation_child(&mut child),
        });
    }

    let mut stop_started = None;
    let mut next_pulse = Instant::now();
    let mut pending = None;
    loop {
        match child.poll_exit() {
            Ok(Some(status)) => return Ok(status),
            Ok(None) => {}
            Err(error) => {
                drop(pulse.take());
                return Err(ObservationWorkerError::Wait {
                    error: error.kind(),
                    cleanup: cleanup_observation_child(&mut child),
                });
            }
        }
        if stop_started.is_none()
            && !matches!(parent_loss.try_recv(), Err(mpsc::TryRecvError::Empty))
        {
            // EOF, unexpected bytes or monitor failure all mean stop. No data
            // is ever copied into the worker's private lifetime pipe.
            drop(pulse.take());
            stop_started = Some(Instant::now());
        }
        if stop_started.is_some_and(|started| started.elapsed() >= WORKER_STOP_GRACE) {
            return Err(ObservationWorkerError::ParentStopTimeout {
                cleanup: cleanup_observation_child(&mut child),
            });
        }
        if let Some(channel) = pulse.as_ref() {
            let now = Instant::now();
            let result = (|| {
                if let Some(started) = pending {
                    if now.duration_since(started) >= RUNTIME_PULSE_TIMEOUT {
                        return Err(RuntimePulseFailure::Timeout);
                    }
                    match channel.replies.try_recv() {
                        Ok(reply) => {
                            reply?;
                            identity::verify(&mut child, &snapshot)
                                .map_err(RuntimePulseFailure::Identity)?;
                            pending = None;
                            next_pulse = now + RUNTIME_PULSE_INTERVAL;
                        }
                        Err(mpsc::TryRecvError::Empty) => {}
                        Err(mpsc::TryRecvError::Disconnected) => {
                            return Err(RuntimePulseFailure::Disconnected);
                        }
                    }
                } else if now >= next_pulse {
                    identity::verify(&mut child, &snapshot)
                        .map_err(RuntimePulseFailure::Identity)?;
                    channel
                        .send
                        .try_send(())
                        .map_err(|_| RuntimePulseFailure::Disconnected)?;
                    pending = Some(now);
                }
                Ok(())
            })();
            if let Err(cause) = result {
                drop(pulse.take());
                return Err(ObservationWorkerError::RuntimePulse {
                    cause,
                    cleanup: cleanup_observation_child(&mut child),
                });
            }
        }
        thread::sleep(WORKER_POLL_INTERVAL);
    }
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
    drive: impl FnOnce(&mut ChallengedPipeSession<'static>),
) -> Result<OwnedPipeOutcome, BundledWorkerError> {
    match open_bundled_worker_session(registry, root, python, kind, heartbeat_count) {
        Ok(mut session) => {
            drive(&mut session);
            Ok(session.finish())
        }
        Err(BundledWorkerSessionError::Setup(error)) => Err(error),
        Err(BundledWorkerSessionError::Proof(outcome)) => Ok(outcome),
    }
}

/// Start an owned, bounded diagnostic session for one fixed bundled worker.
/// The proof registry is borrowed only during startup; multiple sessions can
/// coexist using the same registry. The static lifetime denotes owned child
/// custody, not an unlimited session lifetime. Host must drive tick/pulse.
/// This does not start the normal worker RPC or grant execution authority.
// @dev-id NOVA10-RUNTIME-BUNDLED-004
// @purpose Allow the native host to retain independent verified worker sessions.
// @contract No registry borrow, child handle or bootstrap key escapes separately.
pub fn open_bundled_worker_session(
    registry: &mut ProofRegistry,
    root: &Path,
    python: &Path,
    kind: BundledWorkerKind,
    heartbeat_count: usize,
) -> Result<ChallengedPipeSession<'static>, BundledWorkerSessionError> {
    if !(1..=MAX_CHALLENGED_HEARTBEATS).contains(&heartbeat_count) {
        return Err(BundledWorkerError::InvalidHeartbeatBudget.into());
    }
    if !python.is_absolute() || !python.is_file() {
        return Err(BundledWorkerError::InvalidInterpreter.into());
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
    let attempt = ProcessProofAttempt::begin_owned(
        registry,
        OwnedChild::adopt(child),
        session,
        challenge,
        launch_key,
        PROOF_TIMEOUT,
    )
    .map_err(BundledWorkerError::Attempt)?;
    attempt
        .open_challenged_session(key, heartbeat_count)
        .map_err(BundledWorkerSessionError::Proof)
}

/// One bounded diagnostic scope owned by the host. Each fixed worker kind
/// may be attempted once, even if setup or cleanup fails. This avoids silently
/// replacing an uncertain child within the same scope. No normal RPC admission.
#[must_use]
pub struct BundledWorkerSessions {
    registry: ProofRegistry,
    attempted: [bool; 2],
    sessions: [Option<ChallengedPipeSession<'static>>; 2],
}

impl Default for BundledWorkerSessions {
    fn default() -> Self {
        Self {
            registry: ProofRegistry::new(std::time::Instant::now()),
            attempted: [false; 2],
            sessions: [None, None],
        }
    }
}

impl BundledWorkerSessions {
    // @dev-id NOVA10-RUNTIME-BUNDLED-005
    // @purpose Keep fixed Goal/Plugin custody in one host scope.
    // @reason Reject duplicate attempts, including after uncertain cleanup.
    // @contract One attempt per kind; caller drives deadlines; no execution grant.
    pub fn open(
        &mut self,
        root: &Path,
        python: &Path,
        kind: BundledWorkerKind,
        heartbeat_count: usize,
    ) -> Result<(), BundledWorkerSessionError> {
        let slot = kind.slot();
        if self.attempted[slot] {
            return Err(BundledWorkerError::SessionAlreadyStarted.into());
        }
        self.attempted[slot] = true;
        let session =
            open_bundled_worker_session(&mut self.registry, root, python, kind, heartbeat_count)?;
        self.sessions[slot] = Some(session);
        Ok(())
    }

    fn session_mut(
        &mut self,
        kind: BundledWorkerKind,
    ) -> Result<&mut ChallengedPipeSession<'static>, BundledWorkerError> {
        self.sessions[kind.slot()]
            .as_mut()
            .ok_or(BundledWorkerError::SessionNotOpen)
    }

    pub fn tick(&mut self, kind: BundledWorkerKind) -> Result<(), BundledWorkerError> {
        self.session_mut(kind)?
            .tick()
            .map_err(BundledWorkerError::Attempt)
    }

    pub fn pulse(&mut self, kind: BundledWorkerKind) -> Result<(), BundledWorkerError> {
        self.session_mut(kind)?
            .pulse()
            .map_err(BundledWorkerError::Attempt)
    }

    /// Explicitly finalize a selected child; an incomplete observation is
    /// reported as such, even when direct child/reader cleanup succeeds.
    pub fn finish(
        &mut self,
        kind: BundledWorkerKind,
    ) -> Result<OwnedPipeOutcome, BundledWorkerError> {
        self.sessions[kind.slot()]
            .take()
            .map(ChallengedPipeSession::finish)
            .ok_or(BundledWorkerError::SessionNotOpen)
    }

    /// Finish every retained child without short-circuiting on a peer failure.
    /// Results are ordered Goal, Plugin; None means no retained session.
    /// Dropping this scope without explicit finish is only best-effort cleanup.
    #[must_use]
    pub fn finish_all(&mut self) -> [Option<OwnedPipeOutcome>; 2] {
        [
            self.sessions[BundledWorkerKind::Goal.slot()]
                .take()
                .map(ChallengedPipeSession::finish),
            self.sessions[BundledWorkerKind::Plugin.slot()]
                .take()
                .map(ChallengedPipeSession::finish),
        ]
    }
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
    let mut sessions = BundledWorkerSessions::default();
    for worker in [BundledWorkerKind::Goal, BundledWorkerKind::Plugin] {
        let failure = |cause| BundledWorkerPreflightError { worker, cause };
        let outcome = match sessions.open(root, python, worker, STARTUP_HEARTBEATS) {
            Ok(()) => {
                for _ in 0..STARTUP_HEARTBEATS {
                    if sessions.pulse(worker).is_err() {
                        break;
                    }
                }
                sessions.finish(worker).map_err(failure)?
            }
            Err(BundledWorkerSessionError::Setup(error)) => return Err(failure(error)),
            Err(BundledWorkerSessionError::Proof(outcome)) => outcome,
        };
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
    fn host_scope_rejects_missing_and_repeated_attempts() {
        let mut sessions = BundledWorkerSessions::default();
        let kind = BundledWorkerKind::Goal;
        assert_eq!(sessions.tick(kind), Err(BundledWorkerError::SessionNotOpen));
        assert_eq!(
            sessions.pulse(kind),
            Err(BundledWorkerError::SessionNotOpen)
        );
        assert!(matches!(
            sessions.finish(kind),
            Err(BundledWorkerError::SessionNotOpen)
        ));
        assert!(matches!(
            sessions.open(Path::new("."), Path::new("python"), kind, 0),
            Err(BundledWorkerSessionError::Setup(
                BundledWorkerError::InvalidHeartbeatBudget
            ))
        ));
        assert!(matches!(
            sessions.open(Path::new("."), Path::new("python"), kind, 1),
            Err(BundledWorkerSessionError::Setup(
                BundledWorkerError::SessionAlreadyStarted
            ))
        ));
        assert!(matches!(
            sessions.open(
                Path::new("."),
                Path::new("python"),
                BundledWorkerKind::Plugin,
                0
            ),
            Err(BundledWorkerSessionError::Setup(
                BundledWorkerError::InvalidHeartbeatBudget
            ))
        ));
        assert!(sessions
            .finish_all()
            .into_iter()
            .all(|outcome| outcome.is_none()));
    }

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
                    &mut registry,
                    Path::new("."),
                    Path::new("python"),
                    BundledWorkerKind::Goal,
                    count,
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
        assert!(matches!(
            result,
            Err(BundledWorkerError::InvalidHeartbeatBudget)
        ));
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
