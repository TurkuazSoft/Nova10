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
use nova10_ipc::session::Observation;
use std::{io, process::ExitStatus, time::Instant};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum WorkerError {
    Policy(SupervisorError),
    ChildExited(ExitStatus),
    ProcessIo(io::ErrorKind),
    CleanupFailed(io::ErrorKind),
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

    fn stop(&mut self, error: WorkerError) -> WorkerError {
        self.supervisor.cancel();
        match self.child.terminate_and_reap() {
            Ok(_) => error,
            Err(error) => WorkerError::CleanupFailed(error.kind()),
        }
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
            Err(error) => Err(self.stop(WorkerError::ProcessIo(error.kind()))),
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
            Err(error) => Err(self.stop(WorkerError::Policy(error))),
        }
    }

    pub fn tick(&mut self, now: Instant) -> Result<(), WorkerError> {
        self.check_child()?;
        match self.supervisor.tick(now) {
            Ok(()) => Ok(()),
            Err(error) => Err(self.stop(WorkerError::Policy(error))),
        }
    }

    pub fn cancel(&mut self) -> Result<ExitStatus, WorkerError> {
        self.supervisor.cancel();
        self.child
            .terminate_and_reap()
            .map_err(|error| WorkerError::CleanupFailed(error.kind()))
    }
}
