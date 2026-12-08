// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/observed_child.rs
// Amac: Child lifecycle ve IPC gozlem politikasini birlestirir
// Modul - Rust
// Version: 0.1.0
// Aciklama: Host tarafindan surulen, yetkisiz worker gozlemi ve cleanup
// Bagimli Oldugu Katman: Runtime | IPC

#[cfg(any(target_os = "linux", all(windows, feature = "experimental-auth")))]
use crate::identity::{self, ProcessSnapshot};
use crate::{
    child::OwnedChild,
    identity::IdentityError,
    supervisor::{ObservationSupervisor, Phase, SupervisorError},
};
use nova10_ipc::{session::Observation, stream::StreamError};
use std::{io, process::ExitStatus, time::Instant};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum WorkerError {
    Policy(SupervisorError),
    ChildExited(ExitStatus),
    ProcessIo(io::ErrorKind),
    Transport(StreamError),
    TransportEof,
    Identity(IdentityError),
    CleanupFailed(io::ErrorKind),
    CleanupAfterFailure {
        cause: StopCause,
        cleanup: io::ErrorKind,
    },
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StopCause {
    Policy(SupervisorError),
    ProcessIo(io::ErrorKind),
    Transport(StreamError),
    TransportEof,
    Identity(IdentityError),
}

impl StopCause {
    fn into_worker_error(self) -> WorkerError {
        match self {
            Self::Policy(error) => WorkerError::Policy(error),
            Self::ProcessIo(kind) => WorkerError::ProcessIo(kind),
            Self::Transport(error) => WorkerError::Transport(error),
            Self::TransportEof => WorkerError::TransportEof,
            Self::Identity(error) => WorkerError::Identity(error),
        }
    }
}

// @dev-id NOVA10-RUNTIME-005
// @purpose Ilk hata ile cleanup sonucunu birlikte saklar.
// @reason Cleanup hatasi asil guvenlik olayini gizlememeli.
fn stop_outcome(cause: StopCause, cleanup: io::Result<ExitStatus>) -> WorkerError {
    match cleanup {
        Ok(_) => cause.into_worker_error(),
        Err(error) => WorkerError::CleanupAfterFailure {
            cause,
            cleanup: error.kind(),
        },
    }
}

/// Host-driven composition. Input frames and time must come from the host.
/// It does not establish peer identity, authenticate or dispatch requests.
#[must_use]
pub struct ObservedChild {
    child: OwnedChild,
    supervisor: ObservationSupervisor,
}

impl ObservedChild {
    pub fn new(child: OwnedChild, supervisor: ObservationSupervisor) -> Self {
        Self { child, supervisor }
    }

    #[cfg(any(target_os = "linux", all(windows, feature = "experimental-auth")))]
    pub(crate) fn verify_instance(
        &mut self,
        snapshot: &ProcessSnapshot,
    ) -> Result<(), WorkerError> {
        self.check_child()?;
        if let Err(error) = identity::verify(&mut self.child, snapshot) {
            return Err(self.stop(StopCause::Identity(error)));
        }
        Ok(())
    }

    pub fn phase(&self) -> Phase {
        self.supervisor.phase()
    }

    fn stop(&mut self, cause: StopCause) -> WorkerError {
        self.supervisor.cancel();
        stop_outcome(cause, self.child.terminate_and_reap())
    }

    fn check_child(&mut self) -> Result<(), WorkerError> {
        if let Phase::Closed(reason) = self.supervisor.phase() {
            return Err(WorkerError::Policy(SupervisorError::Closed(reason)));
        }
        match self.child.poll_exit() {
            Ok(None) => Ok(()),
            Ok(Some(status)) => {
                self.supervisor.cancel();
                Err(WorkerError::ChildExited(status))
            }
            Err(error) => Err(self.stop(StopCause::ProcessIo(error.kind()))),
        }
    }

    // @dev-id NOVA10-RUNTIME-004
    // @purpose Child yasam dongusu ve gozlem kurallarini birlikte uygular.
    // @reason Gecersiz mesaj veya zaman asiminda sahip olunan child temizlenmeli.
    // @contract No dispatch, no authentication; cleanup failure is explicit.
    pub fn observe(&mut self, now: Instant, frame: &[u8]) -> Result<Observation, WorkerError> {
        self.check_child()?;
        match self.supervisor.observe(now, frame) {
            Ok(observation) => Ok(observation),
            Err(error) => Err(self.stop(StopCause::Policy(error))),
        }
    }

    // @dev-id NOVA10-RUNTIME-006
    // @purpose Transport EOF veya hata durumunda child gozlemini kapatir.
    // @reason Bozuk veya kopmus kanal uzerinden oturum acik kalmamali.
    // @contract Host supplies read result; this does not bound the read itself.
    pub fn receive(
        &mut self,
        now: Instant,
        result: Result<Option<Vec<u8>>, StreamError>,
    ) -> Result<Observation, WorkerError> {
        if let Phase::Closed(reason) = self.supervisor.phase() {
            return Err(WorkerError::Policy(SupervisorError::Closed(reason)));
        }
        match result {
            Ok(Some(frame)) => self.observe(now, &frame),
            Ok(None) => Err(self.stop(StopCause::TransportEof)),
            Err(error) => Err(self.stop(StopCause::Transport(error))),
        }
    }

    pub fn tick(&mut self, now: Instant) -> Result<(), WorkerError> {
        self.check_child()?;
        match self.supervisor.tick(now) {
            Ok(()) => Ok(()),
            Err(error) => Err(self.stop(StopCause::Policy(error))),
        }
    }

    pub fn cancel(&mut self) -> Result<ExitStatus, WorkerError> {
        self.supervisor.cancel();
        self.child
            .terminate_and_reap()
            .map_err(|error| WorkerError::CleanupFailed(error.kind()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::supervisor::CloseReason;

    #[test]
    fn cleanup_error_preserves_original_failure() {
        let cause = StopCause::Policy(SupervisorError::Closed(CloseReason::HelloTimeout));
        let error = stop_outcome(cause, Err(io::ErrorKind::PermissionDenied.into()));
        assert_eq!(
            error,
            WorkerError::CleanupAfterFailure {
                cause,
                cleanup: io::ErrorKind::PermissionDenied,
            }
        );
    }
}

#[cfg(all(
    test,
    any(target_os = "linux", all(windows, feature = "experimental-auth"))
))]
mod identity_tests {
    use super::*;
    use std::{
        process::{Command, Stdio},
        time::Duration,
    };

    #[test]
    fn wrong_instance_closes_observation_and_reaps() {
        // Spawn only the current test binary, with a fixed filter. The fixture
        // waits on its private stdin until this host closes the child.
        fn child() -> OwnedChild {
            OwnedChild::adopt(
                Command::new(std::env::current_exe().unwrap())
                    .args([
                        "--exact",
                        "observed_child::identity_tests::identity_fixture",
                    ])
                    .env_clear()
                    .env("NOVA10_INSTANCE_FIXTURE", "1")
                    .stdin(Stdio::piped())
                    .stdout(Stdio::null())
                    .stderr(Stdio::null())
                    .spawn()
                    .unwrap(),
            )
        }
        let mut other = child();
        let wrong = identity::capture(&mut other).unwrap();
        let policy = ObservationSupervisor::new(
            Instant::now(),
            Duration::from_secs(10),
            Duration::from_secs(10),
        )
        .unwrap();
        let mut worker = ObservedChild::new(child(), policy);
        assert_eq!(
            worker.verify_instance(&wrong),
            Err(WorkerError::Identity(IdentityError::IdentityMismatch))
        );
        assert_eq!(
            worker.phase(),
            Phase::Closed(crate::supervisor::CloseReason::Cancelled)
        );
        assert!(!worker.cancel().unwrap().success());
        other.terminate_and_reap().unwrap();
    }

    #[test]
    fn identity_fixture() {
        use std::io::Read;
        if std::env::var_os("NOVA10_INSTANCE_FIXTURE").is_some() {
            let mut byte = [0; 1];
            assert_eq!(std::io::stdin().read(&mut byte).unwrap(), 0);
        }
    }
}
