// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/pipe_observer.rs
// Amac: Sahip olunan gercek child pipe entegrasyon testleri
// Modul - Rust
// Version: 0.1.0
// Aciklama: Sessiz worker, stalled frame, replay ve reader cleanup
// Bagimli Oldugu Katman: Runtime | IPC | OS

use nova10_core::RequestId;
use nova10_ipc::{
    envelope::{Envelope, MessageKind},
    session::{Observation, SessionError},
    stream::FrameWriter,
};
use nova10_runtime::{
    observed_child::WorkerError,
    pipe_observer::{OutputPipe, PipeObserver, PipeSetupError, ReaderStop},
    supervisor::{CloseReason, Phase, SupervisorError},
};
use std::{
    env,
    io::{self, Read, Write},
    process::{Child, Command, Stdio},
    time::Duration,
};

const MODE: &str = "NOVA10_BOUND_PIPE_FIXTURE";
const WAIT: Duration = Duration::from_secs(10);
const SHORT: Duration = Duration::from_millis(250);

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
fn bound_pipe_fixture() {
    let Some(mode) = env::var_os(MODE) else {
        return;
    };
    if mode == "partial" {
        let mut output = io::stderr().lock();
        output.write_all(&[0, 0, 0, 20, b'1']).unwrap();
        output.flush().unwrap();
    } else if mode != "silent" {
        let mut writer = FrameWriter::new(io::stderr().lock());
        writer
            .write_frame(&frame(MessageKind::Hello, "hello"))
            .unwrap();
        if mode != "hello-only" {
            let id = if mode == "replay" { "hello" } else { "hb" };
            writer
                .write_frame(&frame(MessageKind::Heartbeat, id))
                .unwrap();
        }
    }
    let mut byte = [0_u8; 1];
    assert_eq!(io::stdin().read(&mut byte).unwrap(), 0);
}

fn spawn(mode: &str) -> Child {
    Command::new(env::current_exe().unwrap())
        .args(["--exact", "bound_pipe_fixture", "--nocapture"])
        .env_clear()
        .env(MODE, mode)
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap()
}

fn adopt(mode: &str, hello_timeout: Duration) -> PipeObserver {
    PipeObserver::adopt(spawn(mode), OutputPipe::Stderr, hello_timeout, WAIT).unwrap()
}

fn assert_cleanup(worker: &mut PipeObserver) {
    let outcome = worker.shutdown();
    let exit = outcome.child.unwrap();
    assert_eq!(outcome.reader, ReaderStop::Joined);
    let repeated = worker.shutdown();
    assert_eq!(repeated.child, Ok(exit));
    assert_eq!(repeated.reader, ReaderStop::Joined);
}

#[test]
fn same_child_pipe_observes_hello_and_heartbeat() {
    let mut worker = adopt("normal", WAIT);
    assert_eq!(worker.next_observation(), Ok(Observation::HelloObserved));
    assert_eq!(
        worker.next_observation(),
        Ok(Observation::HeartbeatObserved)
    );
    assert_cleanup(&mut worker);
}

#[test]
fn silent_and_partial_frames_cannot_block_hello_timeout() {
    for mode in ["silent", "partial"] {
        let mut worker = adopt(mode, SHORT);
        assert_eq!(
            worker.next_observation(),
            Err(WorkerError::Policy(SupervisorError::Closed(
                CloseReason::HelloTimeout
            )))
        );
        assert_eq!(worker.phase(), Phase::Closed(CloseReason::HelloTimeout));
        assert_cleanup(&mut worker);
    }
}

#[test]
fn same_child_replay_is_terminal() {
    let mut worker = adopt("replay", WAIT);
    assert_eq!(worker.next_observation(), Ok(Observation::HelloObserved));
    assert_eq!(
        worker.next_observation(),
        Err(WorkerError::Policy(SupervisorError::Rejected(
            SessionError::ReplayedRequest
        )))
    );
    assert_cleanup(&mut worker);
}

#[test]
fn heartbeat_timeout_closes_live_child_and_reader() {
    let mut worker =
        PipeObserver::adopt(spawn("hello-only"), OutputPipe::Stderr, WAIT, SHORT).unwrap();
    assert_eq!(worker.next_observation(), Ok(Observation::HelloObserved));
    let closed = SupervisorError::Closed(CloseReason::HeartbeatTimeout);
    assert_eq!(worker.next_observation(), Err(WorkerError::Policy(closed)));
    assert_eq!(worker.next_observation(), Err(WorkerError::Policy(closed)));
    assert_eq!(worker.phase(), Phase::Closed(CloseReason::HeartbeatTimeout));
    assert_cleanup(&mut worker);
}

#[test]
fn cancelled_observer_never_accepts_another_frame() {
    let mut worker = adopt("normal", WAIT);
    assert_eq!(worker.next_observation(), Ok(Observation::HelloObserved));
    assert_cleanup(&mut worker);
    assert_eq!(
        worker.next_observation(),
        Err(WorkerError::Policy(SupervisorError::Closed(
            CloseReason::Cancelled
        )))
    );
    assert_eq!(worker.phase(), Phase::Closed(CloseReason::Cancelled));
}

#[test]
fn missing_pipe_fails_and_cleans_up() {
    let result = PipeObserver::adopt(spawn("silent"), OutputPipe::Stdout, WAIT, WAIT);
    let error = match result {
        Ok(_) => panic!("missing pipe accepted"),
        Err(error) => error,
    };
    assert_eq!(error.cause, PipeSetupError::MissingPipe);
    assert_eq!(error.cleanup_error, None);
}

#[cfg(any(target_os = "linux", all(windows, feature = "experimental-auth")))]
#[test]
fn exited_child_cannot_start_bound_pipe_observation() {
    let mut child = spawn("silent");
    child.kill().unwrap();
    child.wait().unwrap();
    let result = PipeObserver::adopt(child, OutputPipe::Stderr, WAIT, WAIT);
    let error = match result {
        Ok(_) => panic!("exited child accepted"),
        Err(error) => error,
    };
    assert_eq!(
        error.cause,
        PipeSetupError::Identity(nova10_runtime::identity::IdentityError::ChildExited)
    );
    assert_eq!(error.cleanup_error, None);
}
