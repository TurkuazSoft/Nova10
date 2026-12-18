// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/worker_pipe.rs
// Amac: Gercek child ve private pipe IPC entegrasyon testi
// Modul - Rust
// Version: 0.1.1
// Aciklama: Sabit fixture ile HELLO, heartbeat, reddetme ve cleanup
// Bagimli Oldugu Katman: Runtime | IPC | OS

use nova10_core::RequestId;
use nova10_ipc::{
    envelope::{Envelope, MessageKind},
    session::{Observation, SessionError},
    stream::{FrameReader, FrameWriter, StreamError},
};
use nova10_runtime::{
    child::OwnedChild,
    observed_child::{ObservedChild, WorkerError},
    supervisor::{CloseReason, ObservationSupervisor, Phase, SupervisorError},
};
use std::{
    env,
    io::{self, Read},
    process::{Command, Stdio},
    sync::mpsc::{self, Receiver},
    thread::{self, JoinHandle},
    time::{Duration, Instant},
};

const FIXTURE: &str = "NOVA10_PIPE_FIXTURE";
const WAIT: Duration = Duration::from_secs(10);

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
fn pipe_fixture() {
    let Some(mode) = env::var_os(FIXTURE) else {
        return;
    };
    // libtest writes its own output to stdout; use a separate private pipe.
    let mut writer = FrameWriter::new(io::stderr().lock());
    writer
        .write_frame(&frame(MessageKind::Hello, "hello"))
        .unwrap();
    let kind = if mode == "reject" {
        MessageKind::Request
    } else {
        MessageKind::Heartbeat
    };
    writer.write_frame(&frame(kind, "second")).unwrap();
    // Stay alive until the host explicitly cleans up this direct child.
    let mut byte = [0_u8; 1];
    assert_eq!(io::stdin().read(&mut byte).unwrap(), 0);
}

struct Fixture {
    worker: ObservedChild,
    frames: Receiver<Vec<u8>>,
    reader: JoinHandle<()>,
}

fn spawn(mode: &str, start: Instant) -> Fixture {
    let mut child = Command::new(env::current_exe().unwrap())
        .args(["--exact", "pipe_fixture", "--nocapture"])
        .env_clear()
        .env(FIXTURE, mode)
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let pipe = child.stderr.take().unwrap();
    let child = OwnedChild::adopt(child);
    let policy = ObservationSupervisor::new(start, WAIT, WAIT).unwrap();
    let (sender, frames) = mpsc::sync_channel(2);
    let reader = thread::spawn(move || {
        let mut reader = FrameReader::new(pipe);
        for _ in 0..2 {
            let Ok(Some(frame)) = reader.read_frame() else {
                return;
            };
            if sender.send(frame).is_err() {
                return;
            }
        }
    });
    Fixture {
        worker: ObservedChild::new(child, policy),
        frames,
        reader,
    }
}

#[test]
fn real_child_hello_heartbeat_and_cleanup() {
    let start = Instant::now();
    let mut fixture = spawn("normal", start);
    let hello = fixture.frames.recv_timeout(WAIT).unwrap();
    assert_eq!(
        fixture.worker.observe(Instant::now(), &hello),
        Ok(Observation::HelloObserved)
    );
    let heartbeat = fixture.frames.recv_timeout(WAIT).unwrap();
    assert_eq!(
        fixture.worker.observe(Instant::now(), &heartbeat),
        Ok(Observation::HeartbeatObserved)
    );
    let status = fixture.worker.cancel().unwrap();
    assert_eq!(fixture.worker.cancel().unwrap(), status);
    assert_eq!(
        fixture.worker.phase(),
        Phase::Closed(CloseReason::Cancelled)
    );
    fixture.reader.join().unwrap();
}

#[test]
fn forbidden_request_closes_and_reaps_child() {
    let mut fixture = spawn("reject", Instant::now());
    let hello = fixture.frames.recv_timeout(WAIT).unwrap();
    fixture.worker.observe(Instant::now(), &hello).unwrap();
    let request = fixture.frames.recv_timeout(WAIT).unwrap();
    assert_eq!(
        fixture.worker.observe(Instant::now(), &request),
        Err(WorkerError::Policy(SupervisorError::Rejected(
            SessionError::ExecutionForbidden
        )))
    );
    assert_eq!(
        fixture.worker.phase(),
        Phase::Closed(CloseReason::Cancelled)
    );
    let status = fixture.worker.cancel().unwrap();
    assert!(!status.success());
    fixture.reader.join().unwrap();
}

#[test]
fn hello_timeout_reaps_real_child() {
    let start = Instant::now();
    let mut fixture = spawn("normal", start);
    assert_eq!(
        fixture.worker.tick(start + WAIT),
        Err(WorkerError::Policy(SupervisorError::Closed(
            CloseReason::HelloTimeout
        )))
    );
    assert_eq!(
        fixture.worker.phase(),
        Phase::Closed(CloseReason::HelloTimeout)
    );
    assert!(!fixture.worker.cancel().unwrap().success());
    fixture.reader.join().unwrap();
}

#[test]
fn transport_failure_closes_real_child() {
    let mut fixture = spawn("normal", Instant::now());
    let hello = fixture.frames.recv_timeout(WAIT).unwrap();
    assert_eq!(
        fixture.worker.receive(Instant::now(), Ok(Some(hello))),
        Ok(Observation::HelloObserved)
    );
    assert_eq!(
        fixture
            .worker
            .receive(Instant::now(), Err(StreamError::Truncated)),
        Err(WorkerError::Transport(StreamError::Truncated))
    );
    assert_eq!(
        fixture.worker.phase(),
        Phase::Closed(CloseReason::Cancelled)
    );
    assert!(!fixture.worker.cancel().unwrap().success());
    fixture.reader.join().unwrap();
}

#[test]
fn transport_eof_closes_real_child() {
    let mut fixture = spawn("normal", Instant::now());
    assert_eq!(
        fixture.worker.receive(Instant::now(), Ok(None)),
        Err(WorkerError::TransportEof)
    );
    assert_eq!(
        fixture.worker.phase(),
        Phase::Closed(CloseReason::Cancelled)
    );
    assert_eq!(
        fixture.worker.receive(Instant::now(), Ok(None)),
        Err(WorkerError::Policy(SupervisorError::Closed(
            CloseReason::Cancelled
        )))
    );
    assert!(!fixture.worker.cancel().unwrap().success());
    fixture.reader.join().unwrap();
}

const SNAPSHOT_FIXTURE: &str = "NOVA10_SNAPSHOT_PIPE_FIXTURE";

#[test]
fn snapshot_pipe_fixture() {
    use std::io::Write;
    let Some(mode) = env::var_os(SNAPSHOT_FIXTURE) else {
        return;
    };
    // libtest owns stdout; stderr carries the raw one-shot snapshot.
    match mode.to_str().unwrap() {
        "normal" => io::stderr().write_all(b"N10AS2").unwrap(),
        "oversize" => {
            io::stderr()
                .write_all(&vec![b'x'; nova10_core::MAX_FRAME_BYTES + 1])
                .unwrap();
        }
        "failed" => std::process::exit(7),
        "stall" => thread::sleep(Duration::from_secs(30)),
        _ => panic!("unknown test fixture"),
    }
}

fn snapshot_child(mode: &str) -> std::process::Child {
    let mut command = Command::new(env::current_exe().unwrap());
    command
        .args(["--exact", "snapshot_pipe_fixture", "--nocapture"])
        .env_clear()
        .env(SNAPSHOT_FIXTURE, mode)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    if let Some(root) = env::var_os("SystemRoot") {
        command.env("SystemRoot", root);
    }
    command.spawn().unwrap()
}

#[test]
fn bounded_snapshot_reads_successful_child() {
    use nova10_runtime::pipe_observer::{collect_output, OutputPipe};
    assert_eq!(
        collect_output(snapshot_child("normal"), OutputPipe::Stderr, WAIT).unwrap(),
        b"N10AS2"
    );
}

#[test]
fn bounded_snapshot_rejects_oversize_failed_and_stalled_child() {
    use nova10_runtime::pipe_observer::{collect_output, OutputPipe, OutputReadCause, ReaderStop};
    for (mode, timeout, cause) in [
        ("oversize", WAIT, OutputReadCause::Oversized),
        ("failed", WAIT, OutputReadCause::ChildFailed),
        (
            "stall",
            Duration::from_millis(250),
            OutputReadCause::Timeout,
        ),
    ] {
        let error = collect_output(snapshot_child(mode), OutputPipe::Stderr, timeout).unwrap_err();
        assert_eq!(error.cause, cause);
        assert_eq!(error.cleanup_error, None);
        assert_eq!(error.reader, Some(ReaderStop::Joined));
    }
}
