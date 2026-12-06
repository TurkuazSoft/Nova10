// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/observed_child.rs
// Amac: Child lifecycle ve IPC gozlem politikasini birlestirir
// Modul - Rust
// Version: 0.1.0
// Aciklama: Host tarafindan surulen, yetkisiz worker gozlemi ve cleanup
// Bagimli Oldugu Katman: Runtime | IPC

use crate::{
    child::OwnedChild,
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
}

impl StopCause {
    fn into_worker_error(self) -> WorkerError {
        match self {
            Self::Policy(error) => WorkerError::Policy(error),
            Self::ProcessIo(kind) => WorkerError::ProcessIo(kind),
            Self::Transport(error) => WorkerError::Transport(error),
            Self::TransportEof => WorkerError::TransportEof,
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
