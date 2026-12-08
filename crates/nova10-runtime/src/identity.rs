// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/identity.rs
// Amac: Host-owned child process identity snapshot
// Modul - Rust
// Version: 0.1.0
// Aciklama: Linux procfs ve deneysel Windows original handle sorgusu
// Bagimli Oldugu Katman: Runtime | OS

use crate::child::OwnedChild;
use std::io;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum IdentityError {
    UnsupportedPlatform,
    ChildExited,
    ProcessIo(io::ErrorKind),
    InvalidOsRecord,
    ParentMismatch,
    IdentityMismatch,
    NativeQueryFailed,
}

/// Diagnostic process-instance snapshot. Not a peer credential, capability,
/// pidfd or proof of executable integrity. Never serialize as a bearer token.
#[derive(Clone, Copy, PartialEq, Eq)]
pub struct ProcessSnapshot {
    pid: u32,
    #[cfg(target_os = "linux")]
    parent: u32,
    #[cfg(target_os = "linux")]
    start_ticks: u64,
    #[cfg(all(windows, feature = "experimental-auth"))]
    creation_time: u64,
}

impl ProcessSnapshot {
    /// Canonical diagnostic context for the experimental proof fixture.
    /// Public context only: not a secret, peer credential or unique OS handle.
    #[cfg(all(feature = "experimental-auth", any(target_os = "linux", windows)))]
    pub fn diagnostic_context(&self) -> [u8; 17] {
        let mut bytes = [0; 17];
        bytes[1..5].copy_from_slice(&self.pid.to_be_bytes());
        #[cfg(target_os = "linux")]
        {
            bytes[0] = 1;
            bytes[5..9].copy_from_slice(&self.parent.to_be_bytes());
            bytes[9..].copy_from_slice(&self.start_ticks.to_be_bytes());
        }
        #[cfg(windows)]
        {
            bytes[0] = 2;
            // Parent is not queried on Windows; the reserved field stays zero.
            bytes[9..].copy_from_slice(&self.creation_time.to_be_bytes());
        }
        bytes
    }
}

impl std::fmt::Debug for ProcessSnapshot {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("ProcessSnapshot").finish_non_exhaustive()
    }
}

#[cfg(target_os = "linux")]
mod linux {
    use super::{IdentityError, ProcessSnapshot};
    use std::{fs::File, io::Read};

    const MAX_STAT_BYTES: u64 = 4096;
    // Fields after comm start at field 3 (state). starttime is field 22.
    const START_INDEX: usize = 19;

    pub(super) fn read(pid: u32) -> Result<ProcessSnapshot, IdentityError> {
        let file = File::open(format!("/proc/{pid}/stat"))
            .map_err(|error| IdentityError::ProcessIo(error.kind()))?;
        let mut bytes = Vec::new();
        file.take(MAX_STAT_BYTES + 1)
            .read_to_end(&mut bytes)
            .map_err(|error| IdentityError::ProcessIo(error.kind()))?;
        if bytes.len() as u64 > MAX_STAT_BYTES {
            return Err(IdentityError::InvalidOsRecord);
        }
        parse(&bytes, pid)
    }

    // @dev-id NOVA10-RUNTIME-010
    // @purpose Kernel stat kaydindan PID, parent ve starttime cikarir.
    // @reason Process comm bosluk, parantez ve UTF-8 disi bayt icerebilir.
    // @contract Fixed host procfs; no peer-provided path or record.
    pub(super) fn parse(bytes: &[u8], expected_pid: u32) -> Result<ProcessSnapshot, IdentityError> {
        let invalid = IdentityError::InvalidOsRecord;
        let open = bytes.iter().position(|&b| b == b'(').ok_or(invalid)?;
        let close = bytes.iter().rposition(|&b| b == b')').ok_or(invalid)?;
        if close <= open || open == 0 || bytes[open - 1] != b' ' {
            return Err(invalid);
        }
        let pid: u32 = std::str::from_utf8(&bytes[..open - 1])
            .map_err(|_| invalid)?
            .parse()
            .map_err(|_| invalid)?;
        if pid != expected_pid || pid == 0 {
            return Err(invalid);
        }
        let tail = bytes.get(close + 1..).ok_or(invalid)?;
        if tail.first() != Some(&b' ') {
            return Err(invalid);
        }
        let fields: Vec<&str> = std::str::from_utf8(tail)
            .map_err(|_| invalid)?
            .split_ascii_whitespace()
            .collect();
        let state = fields.first().ok_or(invalid)?;
        if state.len() != 1 {
            return Err(invalid);
        }
        if matches!(*state, "Z" | "X" | "x") {
            return Err(IdentityError::ChildExited);
        }
        let parent = fields
            .get(1)
            .ok_or(invalid)?
            .parse::<u32>()
            .map_err(|_| invalid)?;
        let start_ticks = fields
            .get(START_INDEX)
            .ok_or(invalid)?
            .parse::<u64>()
            .map_err(|_| invalid)?;
        Ok(ProcessSnapshot {
            pid,
            parent,
            start_ticks,
        })
    }

    #[cfg(test)]
    mod tests {
        use super::*;

        fn record(state: &str) -> Vec<u8> {
            let mut bytes = b"123 (a ) \xff b) ".to_vec();
            bytes.extend_from_slice(format!("{state} 42 {} 987 0", ["0"; 17].join(" ")).as_bytes());
            bytes
        }

        #[test]
        fn parses_non_utf8_comm_and_last_parenthesis() {
            assert_eq!(
                parse(&record("S"), 123),
                Ok(ProcessSnapshot {
                    pid: 123,
                    parent: 42,
                    start_ticks: 987,
                })
            );
        }

        #[test]
        fn rejects_malformed_mismatched_and_dead_records() {
            assert_eq!(
                parse(b"123 (x) S 42", 123),
                Err(IdentityError::InvalidOsRecord)
            );
            assert_eq!(
                parse(&record("S"), 124),
                Err(IdentityError::InvalidOsRecord)
            );
            assert_eq!(parse(&record("Z"), 123), Err(IdentityError::ChildExited));
        }
    }
}

// @dev-id NOVA10-RUNTIME-011
// @purpose Sahip olunan child icin OS snapshot alir.
// @reason PID tek basina instance veya identity kaniti degildir.
// @contract Diagnostic only; Windows requires opt-in; unsupported platforms reject.
pub fn capture(child: &mut OwnedChild) -> Result<ProcessSnapshot, IdentityError> {
    #[cfg(target_os = "linux")]
    {
        require_live(child)?;
        let snapshot = linux::read(child.diagnostic_pid())?;
        require_live(child)?;
        if snapshot.parent != std::process::id() {
            return Err(IdentityError::ParentMismatch);
        }
        Ok(snapshot)
    }
    #[cfg(all(windows, feature = "experimental-auth"))]
    {
        require_live(child)?;
        let query = win_custody::Process::from_child(child.original_child())
            .map_err(|_| IdentityError::NativeQueryFailed)?;
        let snapshot = capture_windows_process(&query, child.diagnostic_pid())?;
        require_live(child)?;
        Ok(snapshot)
    }
    #[cfg(not(any(target_os = "linux", all(windows, feature = "experimental-auth"))))]
    {
        let _ = child;
        Err(IdentityError::UnsupportedPlatform)
    }
}

// @dev-id NOVA10-RUNTIME-037
// @purpose Orijinal owned Windows process handle uzerinden instance snapshot alir.
// @reason Native askida child ve std child ayni kimlik kontratini kullanmali.
// @contract Diagnostic only; no PID reopen, token attestation or admission.
#[cfg(all(windows, feature = "experimental-auth"))]
pub(crate) fn capture_windows_process(
    query: &win_custody::Process,
    expected_pid: u32,
) -> Result<ProcessSnapshot, IdentityError> {
    use std::time::Duration;
    let require_running = || classify_windows_wait(query.wait(Some(Duration::ZERO)));
    require_running()?;
    let snapshot = read_windows_instance(query)?;
    require_running()?;
    if snapshot.pid != expected_pid {
        return Err(IdentityError::IdentityMismatch);
    }
    Ok(snapshot)
}

#[cfg(all(windows, feature = "experimental-auth"))]
fn read_windows_instance(query: &win_custody::Process) -> Result<ProcessSnapshot, IdentityError> {
    let pid = query.pid().map_err(|_| IdentityError::NativeQueryFailed)?;
    let creation_time = query
        .creation_time()
        .map_err(|_| IdentityError::NativeQueryFailed)?;
    if pid == 0 || creation_time == 0 {
        return Err(IdentityError::InvalidOsRecord);
    }
    Ok(ProcessSnapshot { pid, creation_time })
}

/// A process-exit diagnostic is not evidence of job membership or cleanup.
#[cfg(all(windows, feature = "experimental-auth"))]
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum WindowsExitError {
    StillRunning,
    QueryFailed,
    Identity(IdentityError),
    IdentityMismatch,
    MissingExitCode,
    ExitCodeMismatch,
}

// @dev-id NOVA10-RUNTIME-040
// @purpose Orijinal process handle ile instance ve beklenen exit code dogrular.
// @reason Termination request ve tek basina PID cleanup kaniti degildir.
// @contract Nonblocking diagnostic; no job membership, cleanup receipt or admission.
#[cfg(all(windows, feature = "experimental-auth"))]
pub fn observe_windows_exit(
    query: &win_custody::Process,
    expected: &ProcessSnapshot,
    expected_exit_code: u32,
) -> Result<(), WindowsExitError> {
    use std::time::Duration;
    use win_custody::WaitOutcome;

    match query.wait(Some(Duration::ZERO)) {
        Ok(WaitOutcome::Signaled) => {}
        Ok(WaitOutcome::TimedOut) => return Err(WindowsExitError::StillRunning),
        Ok(WaitOutcome::Abandoned) | Err(_) => return Err(WindowsExitError::QueryFailed),
    }
    let snapshot = read_windows_instance(query).map_err(WindowsExitError::Identity)?;
    if snapshot != *expected {
        return Err(WindowsExitError::IdentityMismatch);
    }
    let code = query
        .exit_code()
        .map_err(|_| WindowsExitError::QueryFailed)?
        .ok_or(WindowsExitError::MissingExitCode)?;
    if code != expected_exit_code {
        return Err(WindowsExitError::ExitCodeMismatch);
    }
    Ok(())
}

// Only a nonsignaled process handle is acceptable for a live observation.
// WAIT_ABANDONED is not a valid live-process result and must fail closed.
#[cfg(all(windows, feature = "experimental-auth"))]
fn classify_windows_wait(
    result: io::Result<win_custody::WaitOutcome>,
) -> Result<(), IdentityError> {
    use win_custody::WaitOutcome;

    match result {
        Ok(WaitOutcome::TimedOut) => Ok(()),
        Ok(WaitOutcome::Signaled) => Err(IdentityError::ChildExited),
        Ok(WaitOutcome::Abandoned) | Err(_) => Err(IdentityError::NativeQueryFailed),
    }
}

#[cfg(all(test, windows, feature = "experimental-auth"))]
mod windows_wait_tests {
    use super::*;
    use win_custody::WaitOutcome;

    #[test]
    fn only_nonsignaled_handle_allows_live_observation() {
        assert_eq!(classify_windows_wait(Ok(WaitOutcome::TimedOut)), Ok(()));
        assert_eq!(
            classify_windows_wait(Ok(WaitOutcome::Signaled)),
            Err(IdentityError::ChildExited)
        );
        assert_eq!(
            classify_windows_wait(Ok(WaitOutcome::Abandoned)),
            Err(IdentityError::NativeQueryFailed)
        );
        assert_eq!(
            classify_windows_wait(Err(io::Error::from(io::ErrorKind::PermissionDenied))),
            Err(IdentityError::NativeQueryFailed)
        );
    }
}

#[cfg(any(target_os = "linux", all(windows, feature = "experimental-auth")))]
fn require_live(child: &mut OwnedChild) -> Result<(), IdentityError> {
    match child.poll_exit() {
        Ok(None) => Ok(()),
        Ok(Some(_)) => Err(IdentityError::ChildExited),
        Err(error) => Err(IdentityError::ProcessIo(error.kind())),
    }
}

/// Recheck a snapshot against the owned child, not a worker claim.
/// This does not attest who wrote the pipe or prevent races after return.
pub fn verify(child: &mut OwnedChild, expected: &ProcessSnapshot) -> Result<(), IdentityError> {
    if capture(child)? != *expected {
        return Err(IdentityError::IdentityMismatch);
    }
    Ok(())
}
