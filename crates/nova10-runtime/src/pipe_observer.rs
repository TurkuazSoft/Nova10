// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/pipe_observer.rs
// Amac: Host child ve pipe sahipligini birlestirir
// Modul - Rust
// Version: 0.1.1
// Aciklama: Sinirli queue, monotonic tick ve kontrollu reader cleanup
// Bagimli Oldugu Katman: Runtime | IPC | OS

#[cfg(any(target_os = "linux", all(windows, feature = "experimental-auth")))]
use crate::identity::{self, ProcessSnapshot};
use crate::{
    child::OwnedChild,
    identity::IdentityError,
    observed_child::{ObservedChild, WorkerError},
    supervisor::{ObservationSupervisor, Phase, SupervisorError},
};
use nova10_core::MAX_FRAME_BYTES;
use nova10_ipc::{
    session::Observation,
    stream::{FrameReader, StreamError},
};
use std::{
    io::{self, Read},
    process::{Child, ExitStatus},
    sync::mpsc::{self, Receiver, RecvTimeoutError},
    thread::{self, JoinHandle},
    time::{Duration, Instant},
};

const TICK_INTERVAL: Duration = Duration::from_millis(20);
const READER_STOP_BUDGET: Duration = Duration::from_secs(5);
type ReadResult = Result<Option<Vec<u8>>, StreamError>;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OutputPipe {
    Stdout,
    Stderr,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PipeSetupError {
    Policy(SupervisorError),
    MissingPipe,
    Identity(IdentityError),
    ReaderStart(io::ErrorKind),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SetupFailure {
    pub cause: PipeSetupError,
    pub cleanup_error: Option<io::ErrorKind>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ReaderStop {
    Joined,
    Panicked,
    StillRunning,
}

#[derive(Debug)]
pub struct ShutdownOutcome {
    pub child: Result<ExitStatus, WorkerError>,
    pub reader: ReaderStop,
}

/// Observation-only, host-owned direct child output. No peer attestation,
/// write capability or dispatch API. Descendant-held handles remain a risk.
#[must_use]
pub struct PipeObserver {
    worker: ObservedChild,
    #[cfg(any(target_os = "linux", all(windows, feature = "experimental-auth")))]
    snapshot: ProcessSnapshot,
    frames: Option<Receiver<ReadResult>>,
    reader: Option<JoinHandle<()>>,
    reader_outcome: Option<ReaderStop>,
}

fn setup_failure(mut child: OwnedChild, cause: PipeSetupError) -> SetupFailure {
    SetupFailure {
        cause,
        cleanup_error: child.terminate_and_reap().err().map(|error| error.kind()),
    }
}

impl PipeObserver {
    // @dev-id NOVA10-RUNTIME-007
    // @purpose Ayni Child nesnesinden pipe ve process sahipligini alir.
    // @reason Ayrica verilen stream ile yanlis child eslestirmesini engeller.
    // @contract Trusted host input only; pipe inheritance is not OS attestation.
    pub fn adopt(
        mut child: Child,
        output: OutputPipe,
        hello_timeout: Duration,
        heartbeat_timeout: Duration,
    ) -> Result<Self, SetupFailure> {
        let pipe: Option<Box<dyn Read + Send>> = match output {
            OutputPipe::Stdout => child.stdout.take().map(|pipe| Box::new(pipe) as _),
            OutputPipe::Stderr => child.stderr.take().map(|pipe| Box::new(pipe) as _),
        };
        let owned = OwnedChild::adopt(child);
        #[cfg(any(target_os = "linux", all(windows, feature = "experimental-auth")))]
        let mut owned = owned;
        let Some(pipe) = pipe else {
            return Err(setup_failure(owned, PipeSetupError::MissingPipe));
        };
        let policy =
            match ObservationSupervisor::new(Instant::now(), hello_timeout, heartbeat_timeout) {
                Ok(policy) => policy,
                Err(error) => return Err(setup_failure(owned, PipeSetupError::Policy(error))),
            };
        #[cfg(any(target_os = "linux", all(windows, feature = "experimental-auth")))]
        let snapshot = match identity::capture(&mut owned) {
            Ok(snapshot) => snapshot,
            Err(error) => return Err(setup_failure(owned, PipeSetupError::Identity(error))),
        };
        // A single queued frame plus the reader's current frame bounds memory.
        let (sender, frames) = mpsc::sync_channel(1);
        let reader = match thread::Builder::new().spawn(move || {
            let mut reader = FrameReader::new(pipe);
            loop {
                let result = reader.read_frame();
                let terminal = !matches!(&result, Ok(Some(_)));
                if sender.send(result).is_err() || terminal {
                    break;
                }
            }
        }) {
            Ok(reader) => reader,
            Err(error) => {
                return Err(setup_failure(
                    owned,
                    PipeSetupError::ReaderStart(error.kind()),
                ))
            }
        };
        Ok(Self {
            worker: ObservedChild::new(owned, policy),
            #[cfg(any(target_os = "linux", all(windows, feature = "experimental-auth")))]
            snapshot,
            frames: Some(frames),
            reader: Some(reader),
            reader_outcome: None,
        })
    }

    pub fn phase(&self) -> Phase {
        self.worker.phase()
    }

    // @dev-id NOVA10-RUNTIME-008
    // @purpose Host saatini kullanarak sessiz veya stalled pipe'i denetler.
    // @reason Blocking read, HELLO ve heartbeat deadline'ini atlatmamali.
    // @contract Host wait is polled; OS cleanup and scheduling may exceed budget.
    pub fn next_observation(&mut self) -> Result<Observation, WorkerError> {
        let result = self.wait_observation();
        if result.is_err() {
            self.frames.take();
        }
        result
    }

    fn wait_observation(&mut self) -> Result<Observation, WorkerError> {
        loop {
            self.worker.tick(Instant::now())?;
            let Some(frames) = &self.frames else {
                return self.worker.receive(Instant::now(), Ok(None));
            };
            match frames.recv_timeout(TICK_INTERVAL) {
                Ok(frame) => {
                    #[cfg(any(target_os = "linux", all(windows, feature = "experimental-auth")))]
                    if matches!(&frame, Ok(Some(_))) {
                        self.worker.verify_instance(&self.snapshot)?;
                    }
                    return self.worker.receive(Instant::now(), frame);
                }
                Err(RecvTimeoutError::Timeout) => {}
                Err(RecvTimeoutError::Disconnected) => {
                    return self.worker.receive(Instant::now(), Ok(None))
                }
            }
        }
    }

    // @dev-id NOVA10-RUNTIME-009
    // @purpose Reader cleanup sonucunu child cleanup sonucundan ayri raporlar.
    // @reason Inherited pipe handle nedeniyle sonsuz join yapilmamali.
    pub fn shutdown(&mut self) -> ShutdownOutcome {
        self.frames.take();
        let child = self.worker.cancel();
        let reader = self.stop_reader();
        ShutdownOutcome { child, reader }
    }

    fn stop_reader(&mut self) -> ReaderStop {
        if let Some(outcome) = self.reader_outcome {
            return outcome;
        }
        let outcome = join_reader_with_budget(&mut self.reader);
        if outcome != ReaderStop::StillRunning {
            self.reader_outcome = Some(outcome);
        }
        outcome
    }
}

// Reuse the observation reader cleanup budget for the experimental proof pipe.
// An unfinished handle stays with its caller; no OS cancellation is implied.
pub(crate) fn join_reader_with_budget(reader: &mut Option<JoinHandle<()>>) -> ReaderStop {
    let Some(handle) = reader.as_ref() else {
        return ReaderStop::StillRunning;
    };
    let start = Instant::now();
    while !handle.is_finished() {
        let remaining = READER_STOP_BUDGET.saturating_sub(start.elapsed());
        if remaining.is_zero() {
            return ReaderStop::StillRunning;
        }
        thread::sleep(TICK_INTERVAL.min(remaining));
    }
    if reader.take().expect("reader present").join().is_ok() {
        ReaderStop::Joined
    } else {
        ReaderStop::Panicked
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OutputReadCause {
    MissingPipe,
    ReaderStart(io::ErrorKind),
    Read(io::ErrorKind),
    Oversized,
    Timeout,
    ReaderDisconnected,
    ProcessIo(io::ErrorKind),
    ChildFailed,
    ReaderCleanup,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct OutputReadFailure {
    pub cause: OutputReadCause,
    pub cleanup_error: Option<io::ErrorKind>,
    pub reader: Option<ReaderStop>,
}

// @dev-id NOVA10-OUTPUT-001
// @purpose Bound a trusted one-shot child snapshot by size, time and exit status.
// @reason A stalled exporter must not indefinitely block native policy queries.
// @contract Direct child only; no worker authentication or execution grant.
pub fn collect_output(
    mut child: Child,
    output: OutputPipe,
    timeout: Duration,
) -> Result<Vec<u8>, OutputReadFailure> {
    let start = Instant::now();
    let pipe: Option<Box<dyn Read + Send>> = match output {
        OutputPipe::Stdout => child.stdout.take().map(|pipe| Box::new(pipe) as _),
        OutputPipe::Stderr => child.stderr.take().map(|pipe| Box::new(pipe) as _),
    };
    let mut owned = OwnedChild::adopt(child);
    let failure = |owned: &mut OwnedChild, cause, reader: &mut Option<JoinHandle<()>>| {
        let cleanup_error = owned.terminate_and_reap().err().map(|error| error.kind());
        let reader = if reader.is_some() {
            Some(join_reader_with_budget(reader))
        } else {
            None
        };
        OutputReadFailure {
            cause,
            cleanup_error,
            reader,
        }
    };
    let Some(pipe) = pipe else {
        return Err(failure(&mut owned, OutputReadCause::MissingPipe, &mut None));
    };
    let (sender, receiver) = mpsc::sync_channel(1);
    let mut reader = match thread::Builder::new().spawn(move || {
        let mut data = Vec::new();
        let result = pipe
            .take((MAX_FRAME_BYTES + 1) as u64)
            .read_to_end(&mut data)
            .map(|_| data)
            .map_err(|error| OutputReadCause::Read(error.kind()));
        let _ = sender.send(result);
    }) {
        Ok(handle) => Some(handle),
        Err(error) => {
            return Err(failure(
                &mut owned,
                OutputReadCause::ReaderStart(error.kind()),
                &mut None,
            ))
        }
    };
    let result = (|| {
        let remaining = timeout.saturating_sub(start.elapsed());
        if remaining.is_zero() {
            return Err(OutputReadCause::Timeout);
        }
        let data = receiver
            .recv_timeout(remaining)
            .map_err(|error| match error {
                RecvTimeoutError::Timeout => OutputReadCause::Timeout,
                RecvTimeoutError::Disconnected => OutputReadCause::ReaderDisconnected,
            })??;
        if data.len() > MAX_FRAME_BYTES {
            return Err(OutputReadCause::Oversized);
        }
        loop {
            let remaining = timeout.saturating_sub(start.elapsed());
            if remaining.is_zero() {
                return Err(OutputReadCause::Timeout);
            }
            match owned
                .poll_exit()
                .map_err(|error| OutputReadCause::ProcessIo(error.kind()))?
            {
                Some(status) if status.success() => return Ok(data),
                Some(_) => return Err(OutputReadCause::ChildFailed),
                None => thread::sleep(TICK_INTERVAL.min(remaining)),
            }
        }
    })();
    drop(receiver);
    match result {
        Err(cause) => Err(failure(&mut owned, cause, &mut reader)),
        Ok(data) => {
            let stopped = join_reader_with_budget(&mut reader);
            if stopped != ReaderStop::Joined {
                return Err(OutputReadFailure {
                    cause: OutputReadCause::ReaderCleanup,
                    cleanup_error: None,
                    reader: Some(stopped),
                });
            }
            Ok(data)
        }
    }
}
