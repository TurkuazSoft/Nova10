// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/python_worker.rs
// Amac: Gercek Rust/Python IPC uyumluluk testleri
// Modul - Rust
// Version: 0.1.0
// Aciklama: Sabit Python fixture, iki yonlu pipe ve fail-closed lifecycle
// Bagimli Oldugu Katman: Runtime | IPC | Test

use nova10_core::RequestId;
use nova10_ipc::{
    envelope::{Envelope, EnvelopeError, MessageKind},
    session::{Observation, SessionError},
    stream::{FrameReader, FrameWriter},
};
use nova10_runtime::{
    child::OwnedChild,
    observed_child::{ObservedChild, WorkerError},
    supervisor::{CloseReason, ObservationSupervisor, Phase, SupervisorError},
};
use std::{
    env,
    path::PathBuf,
    process::{ChildStdin, Command, Stdio},
    sync::mpsc::{self, Receiver},
    thread::{self, JoinHandle},
    time::{Duration, Instant},
};

const WAIT: Duration = Duration::from_secs(10);
const PYTHON_ENV: &str = "NOVA10_TEST_PYTHON";

struct Fixture {
    worker: ObservedChild,
    writer: FrameWriter<ChildStdin>,
    frames: Receiver<Vec<u8>>,
    reader: JoinHandle<()>,
}

fn spawn(mode: &str) -> Fixture {
    let python = PathBuf::from(env::var_os(PYTHON_ENV).expect("set absolute test Python path"));
    assert!(python.is_absolute() && python.is_file());
    let script = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("tests")
        .join("fixtures")
        .join("observation_worker.py");
    let mut command = Command::new(python);
    command
        .args(["-I", "-S", "-u"])
        .arg(script)
        .arg(mode)
        .env_clear()
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    #[cfg(windows)]
    if let Some(root) = env::var_os("SystemRoot") {
        command.env("SystemRoot", root);
    }
    let mut child = command.spawn().unwrap();
    let input = child.stdin.take().unwrap();
    let output = child.stdout.take().unwrap();
    let owned = OwnedChild::adopt(child);
    let policy = ObservationSupervisor::new(Instant::now(), WAIT, WAIT).unwrap();
    let (sender, frames) = mpsc::sync_channel(2);
    let reader = thread::spawn(move || {
        let mut reader = FrameReader::new(output);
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
        worker: ObservedChild::new(owned, policy),
        writer: FrameWriter::new(input),
        frames,
        reader,
    }
}

impl Fixture {
    fn exchange(&mut self) -> Vec<u8> {
        let hello = self.frames.recv_timeout(WAIT).unwrap();
        assert_eq!(
            self.worker.observe(Instant::now(), &hello),
            Ok(Observation::HelloObserved)
        );
        let probe = Envelope {
            kind: MessageKind::Heartbeat,
            request_id: RequestId::parse("host-probe").unwrap(),
            payload: "",
        }
        .encode()
        .unwrap();
        self.writer.write_frame(&probe).unwrap();
        self.frames.recv_timeout(WAIT).unwrap()
    }

    fn finish(mut self) {
        let status = self.worker.cancel().unwrap();
        assert_eq!(self.worker.cancel().unwrap(), status);
        assert_eq!(self.worker.phase(), Phase::Closed(CloseReason::Cancelled));
        self.reader.join().unwrap();
    }
}

#[test]
#[ignore = "requires explicit trusted Python interpreter; mandatory separate CI step"]
fn python_wire_round_trip() {
    let mut fixture = spawn("normal");
    let response = fixture.exchange();
    assert_eq!(
        fixture.worker.observe(Instant::now(), &response),
        Ok(Observation::HeartbeatObserved)
    );
    fixture.finish();
}

#[test]
#[ignore = "requires explicit trusted Python interpreter; mandatory separate CI step"]
fn python_rejection_cases_close_and_reap() {
    for (mode, expected) in [
        ("reject", SessionError::ExecutionForbidden),
        ("replay", SessionError::ReplayedRequest),
        (
            "version",
            SessionError::InvalidEnvelope(EnvelopeError::UnsupportedVersion),
        ),
    ] {
        let mut fixture = spawn(mode);
        let response = fixture.exchange();
        assert_eq!(
            fixture.worker.observe(Instant::now(), &response),
            Err(WorkerError::Policy(SupervisorError::Rejected(expected)))
        );
        assert!(!fixture.worker.cancel().unwrap().success());
        fixture.finish();
    }
}
