// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/lifecycle.rs
// Amac: Worker gozlem lifecycle kontrat testleri
// Modul - Rust
// Version: 0.1.0
// Aciklama: Deterministik timeout, replay ve terminal durum kontrolleri
// Bagimli Oldugu Katman: Runtime | IPC

use nova10_core::RequestId;
use nova10_ipc::envelope::{Envelope, MessageKind};
use nova10_ipc::session::{Observation, SessionError, MAX_OBSERVED_MESSAGES};
use nova10_runtime::supervisor::{CloseReason, ObservationSupervisor, Phase, SupervisorError};
use std::time::{Duration, Instant};

const HELLO_TIMEOUT: Duration = Duration::from_secs(5);
const HEARTBEAT_TIMEOUT: Duration = Duration::from_secs(3);

fn supervisor(start: Instant) -> ObservationSupervisor {
    ObservationSupervisor::new(start, HELLO_TIMEOUT, HEARTBEAT_TIMEOUT).unwrap()
}

fn frame(kind: MessageKind, id: &str) -> Vec<u8> {
    Envelope {
        kind,
        request_id: RequestId::parse(id).unwrap(),
        payload: "",
    }
    .encode()
    .unwrap()
}

#[test]
fn hello_at_deadline_is_rejected_permanently() {
    let start = Instant::now();
    let mut worker = supervisor(start);
    let hello = frame(MessageKind::Hello, "hello");
    let closed = SupervisorError::Closed(CloseReason::HelloTimeout);
    assert_eq!(worker.observe(start + HELLO_TIMEOUT, &hello), Err(closed));
    assert_eq!(worker.observe(start, &hello), Err(closed));
    worker.cancel();
    assert_eq!(worker.phase(), Phase::Closed(CloseReason::HelloTimeout));
}

#[test]
fn accepted_heartbeat_renews_deadline() {
    let start = Instant::now();
    let mut worker = supervisor(start);
    assert_eq!(
        worker.observe(start, &frame(MessageKind::Hello, "hello")),
        Ok(Observation::HelloObserved)
    );
    let heartbeat_time = start + Duration::from_secs(2);
    assert_eq!(
        worker.observe(heartbeat_time, &frame(MessageKind::Heartbeat, "hb")),
        Ok(Observation::HeartbeatObserved)
    );
    assert_eq!(worker.tick(start + HEARTBEAT_TIMEOUT), Ok(()));
    assert_eq!(
        worker.tick(heartbeat_time + HEARTBEAT_TIMEOUT),
        Err(SupervisorError::Closed(CloseReason::HeartbeatTimeout))
    );
}

#[test]
fn rejected_frames_do_not_extend_lifetime() {
    let start = Instant::now();
    let mut worker = supervisor(start);
    worker
        .observe(start, &frame(MessageKind::Hello, "hello"))
        .unwrap();
    let late = start + Duration::from_secs(2);
    assert_eq!(
        worker.observe(late, &frame(MessageKind::Hello, "hello")),
        Err(SupervisorError::Rejected(SessionError::ReplayedRequest))
    );
    assert_eq!(
        worker.observe(late, &frame(MessageKind::Request, "req")),
        Err(SupervisorError::Rejected(SessionError::ExecutionForbidden))
    );
    assert_eq!(
        worker.tick(start + HEARTBEAT_TIMEOUT),
        Err(SupervisorError::Closed(CloseReason::HeartbeatTimeout))
    );
}

#[test]
fn monotonic_clock_regression_closes_observation() {
    let start = Instant::now();
    let mut worker = supervisor(start);
    worker.tick(start + Duration::from_secs(1)).unwrap();
    assert_eq!(
        worker.tick(start),
        Err(SupervisorError::Closed(CloseReason::ClockRegression))
    );
}

#[test]
fn cancellation_is_terminal() {
    let start = Instant::now();
    let mut worker = supervisor(start);
    worker.cancel();
    assert_eq!(
        worker.observe(start, &frame(MessageKind::Hello, "hello")),
        Err(SupervisorError::Closed(CloseReason::Cancelled))
    );
}

#[test]
fn zero_timeout_is_invalid() {
    let start = Instant::now();
    assert!(matches!(
        ObservationSupervisor::new(start, Duration::ZERO, HEARTBEAT_TIMEOUT),
        Err(SupervisorError::InvalidTimeout)
    ));
    assert!(matches!(
        ObservationSupervisor::new(start, HELLO_TIMEOUT, Duration::ZERO),
        Err(SupervisorError::InvalidTimeout)
    ));
}

#[test]
fn message_budget_exhaustion_closes_observation() {
    let start = Instant::now();
    let mut worker = supervisor(start);
    worker
        .observe(start, &frame(MessageKind::Hello, "hello"))
        .unwrap();
    for index in 1..MAX_OBSERVED_MESSAGES {
        worker
            .observe(start, &frame(MessageKind::Heartbeat, &index.to_string()))
            .unwrap();
    }
    assert_eq!(
        worker.observe(start, &frame(MessageKind::Heartbeat, "overflow")),
        Err(SupervisorError::Closed(CloseReason::MessageBudgetExhausted))
    );
    assert_eq!(
        worker.tick(start),
        Err(SupervisorError::Closed(CloseReason::MessageBudgetExhausted))
    );
}
