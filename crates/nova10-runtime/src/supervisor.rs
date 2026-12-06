// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/supervisor.rs
// Amac: Worker gozlem yasam dongusu ve timeout politikasi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Monotonik sure, terminal durum ve fail-closed gozlem
// Bagimli Oldugu Katman: IPC

use nova10_ipc::session::{Observation, SessionError, WorkerObservation};
use std::time::{Duration, Instant};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CloseReason {
    HelloTimeout,
    HeartbeatTimeout,
    MessageBudgetExhausted,
    Cancelled,
    ClockRegression,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Phase {
    AwaitingHello,
    Observing,
    Closed(CloseReason),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SupervisorError {
    InvalidTimeout,
    Closed(CloseReason),
    Rejected(SessionError),
}

pub struct ObservationSupervisor {
    observer: WorkerObservation,
    phase: Phase,
    hello_timeout: Duration,
    heartbeat_timeout: Duration,
    last_progress: Instant,
    last_tick: Instant,
}

impl ObservationSupervisor {
    pub fn new(
        now: Instant,
        hello_timeout: Duration,
        heartbeat_timeout: Duration,
    ) -> Result<Self, SupervisorError> {
        if hello_timeout.is_zero() || heartbeat_timeout.is_zero() {
            return Err(SupervisorError::InvalidTimeout);
        }
        Ok(Self {
            observer: WorkerObservation::default(),
            phase: Phase::AwaitingHello,
            hello_timeout,
            heartbeat_timeout,
            last_progress: now,
            last_tick: now,
        })
    }

    pub fn phase(&self) -> Phase {
        self.phase
    }

    fn close(&mut self, reason: CloseReason) -> SupervisorError {
        self.phase = Phase::Closed(reason);
        SupervisorError::Closed(reason)
    }

    // @dev-id NOVA10-RUNTIME-001
    // @purpose Host monotonic clock ile gozlem zaman asimini uygular.
    // @reason Gec veya replay edilen mesajlar kapali oturumu canlandiramaz.
    // @contract Caller is trusted host; no automatic timer or process kill.
    pub fn tick(&mut self, now: Instant) -> Result<(), SupervisorError> {
        let (timeout, reason) = match self.phase {
            Phase::AwaitingHello => (self.hello_timeout, CloseReason::HelloTimeout),
            Phase::Observing => (self.heartbeat_timeout, CloseReason::HeartbeatTimeout),
            Phase::Closed(reason) => return Err(SupervisorError::Closed(reason)),
        };
        if now < self.last_tick {
            return Err(self.close(CloseReason::ClockRegression));
        }
        self.last_tick = now;
        if now.duration_since(self.last_progress) >= timeout {
            return Err(self.close(reason));
        }
        Ok(())
    }

    // @dev-id NOVA10-RUNTIME-002
    // @purpose Yalniz kabul edilen HELLO veya heartbeat ile sureyi yeniler.
    // @reason Gecersiz mesajlar oturumun omrunu uzatmamali.
    // @contract Observation only; never authenticates or authorizes a worker.
    pub fn observe(&mut self, now: Instant, frame: &[u8]) -> Result<Observation, SupervisorError> {
        self.tick(now)?;
        match self.observer.observe(frame) {
            Ok(observation) => {
                self.phase = Phase::Observing;
                self.last_progress = now;
                Ok(observation)
            }
            Err(SessionError::MessageLimitReached) => {
                Err(self.close(CloseReason::MessageBudgetExhausted))
            }
            Err(error) => Err(SupervisorError::Rejected(error)),
        }
    }

    pub fn cancel(&mut self) {
        if !matches!(self.phase, Phase::Closed(_)) {
            self.phase = Phase::Closed(CloseReason::Cancelled);
        }
    }
}
