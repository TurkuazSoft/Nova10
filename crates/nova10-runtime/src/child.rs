// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/child.rs
// Amac: Host tarafindan sahip olunan child surecinin takibi
// Modul - Rust
// Version: 0.1.1
// Aciklama: PID yerine Child nesnesi ile sonlandirma ve reap
// Bagimli Oldugu Katman: Runtime | OS

use std::{
    io,
    process::{Child, ExitStatus},
    thread,
    time::{Duration, Instant},
};

#[cfg(windows)]
use std::os::windows::io::{AsHandle, BorrowedHandle};

const CLEANUP_TIMEOUT: Duration = Duration::from_secs(5);
const CLEANUP_POLL_INTERVAL: Duration = Duration::from_millis(10);

/// Owns a direct child supplied by a trusted host, never a peer-claimed PID.
///
/// This is not a process identity attestation or sandbox. Descendants are
/// outside this contract. Explicit cleanup is required for reliable evidence.
#[must_use]
pub struct OwnedChild {
    child: Child,
    exit: Option<ExitStatus>,
}

impl OwnedChild {
    pub fn adopt(child: Child) -> Self {
        Self { child, exit: None }
    }

    /// Diagnostic PID only; never use it as authentication evidence.
    pub fn diagnostic_pid(&self) -> u32 {
        self.child.id()
    }

    // @dev-id NOVA10-RUNTIME-012
    // @purpose Windows child handle'i sahiplik transferi olmadan sunar.
    // @reason PID ile yeni handle acmak yerine mevcut OS handle'i korunur.
    // @contract Lifetime-bound borrow; no identity or authentication claim.
    #[cfg(windows)]
    pub fn borrow_process_handle(&self) -> BorrowedHandle<'_> {
        self.child.as_handle()
    }

    /// Internal original Child reference; only the opt-in identity adapter
    /// uses it to duplicate the existing process handle.
    #[cfg(all(windows, feature = "experimental-auth"))]
    pub(crate) fn original_child(&self) -> &Child {
        &self.child
    }

    /// Take both original pipe endpoints once; no externally supplied stream.
    #[cfg(all(feature = "experimental-auth", any(target_os = "linux", windows)))]
    pub(crate) fn take_proof_pipes(
        &mut self,
    ) -> Option<(std::process::ChildStdin, std::process::ChildStdout)> {
        let input = self.child.stdin.take()?;
        let output = self.child.stdout.take()?;
        Some((input, output))
    }

    pub fn poll_exit(&mut self) -> io::Result<Option<ExitStatus>> {
        if self.exit.is_none() {
            self.exit = self.child.try_wait()?;
        }
        Ok(self.exit)
    }

    /// Wait for the direct child in a foreground lifecycle and cache its exit.
    /// The caller must take and retain any stdin writer needed during the
    /// wait, since std::process::Child::wait closes its own stdin.
    pub fn wait_for_exit(&mut self) -> io::Result<ExitStatus> {
        if let Some(status) = self.exit {
            return Ok(status);
        }
        let status = self.child.wait()?;
        self.exit = Some(status);
        Ok(status)
    }

    // @dev-id NOVA10-RUNTIME-003
    // @purpose Yalniz sahip olunan dogrudan child surecini kapatir ve reap eder.
    // @reason Disaridan verilen PID ile yanlis surec sonlandirilmamalidir.
    // @contract Idempotent after reap; bounded poll after kill; OS calls may block.
    pub fn terminate_and_reap(&mut self) -> io::Result<ExitStatus> {
        if let Some(status) = self.poll_exit()? {
            return Ok(status);
        }
        if let Err(error) = self.child.kill() {
            // Natural exit can race with termination.
            if let Some(status) = self.poll_exit()? {
                return Ok(status);
            }
            return Err(error);
        }
        let started = Instant::now();
        loop {
            if let Some(status) = self.poll_exit()? {
                return Ok(status);
            }
            let remaining = CLEANUP_TIMEOUT.saturating_sub(started.elapsed());
            if remaining.is_zero() {
                return Err(io::ErrorKind::TimedOut.into());
            }
            thread::sleep(CLEANUP_POLL_INTERVAL.min(remaining));
        }
    }
}

impl Drop for OwnedChild {
    fn drop(&mut self) {
        // Best effort only: callers must explicitly check cleanup results.
        // Do not poll a live child if termination itself failed.
        let _ = self.terminate_and_reap();
    }
}
