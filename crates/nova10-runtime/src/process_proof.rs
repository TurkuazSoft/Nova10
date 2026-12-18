// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/process_proof.rs
// Amac: Deneysel process instance ve MAC proof yasam dongusu
// Modul - Rust
// Version: 0.1.6
// Aciklama: Tek deneme, owned veya borrowed child custody ve typed cleanup
// Bagimli Oldugu Katman: Runtime | IPC | OS

//! Diagnostic composition only. No peer attestation, key distribution,
//! transport admission, task dispatch or capability grant.

use crate::{
    child::OwnedChild,
    identity::{self, IdentityError, ProcessSnapshot},
    pipe_observer::{join_reader_with_budget, ReaderStop},
};
use nova10_ipc::{
    auth_proof::{LaunchKey, ProofError, ProofRegistry},
    auth_transcript::{HelloTranscript, TranscriptError, AUTH_FIELD_BYTES},
    auth_wire::{
        decode_observation_frame, decode_worker_proof, ObservationWireError, ProofWireError,
    },
    message_integrity::{
        IntegrityError, ObservationIntegrity, RuntimeIntegrity, CHALLENGE_PACKET_BYTES,
    },
    stream::{FrameReader, StreamError},
};
use sha2::{Digest, Sha256};
use std::{
    io::{self, Write},
    process::{ChildStdin, ChildStdout, ExitStatus},
    sync::mpsc::{self, Receiver, RecvTimeoutError, Sender, SyncSender},
    thread::{self, JoinHandle},
    time::{Duration, Instant},
};
use zeroize::Zeroizing;

type Field = [u8; AUTH_FIELD_BYTES];
type ReadResult = Result<Option<Vec<u8>>, StreamError>;
const BOOTSTRAP_BYTES: usize = AUTH_FIELD_BYTES * 4;
const DOMAIN: &[u8] = b"NOVA10/DIAGNOSTIC-PROCESS/2\0";
const TICK_INTERVAL: Duration = Duration::from_millis(20);
const DIAGNOSTIC_HEARTBEATS: usize = 2;
pub const MAX_CHALLENGED_HEARTBEATS: usize = 32;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AttemptCause {
    Identity(IdentityError),
    Transcript(TranscriptError),
    Proof(ProofError),
    Integrity(IntegrityError),
    ObservationCleanup,
    ReaderCleanup(ReaderStop),
    Wire(ProofWireError),
    ObservationWire(ObservationWireError),
    SessionMismatch,
    Transport(StreamError),
    TransportEof,
    TransportDisconnected,
    ProofTimeout,
    InvalidBootstrapKey,
    InvalidHeartbeatBudget,
    IncompleteHeartbeatObservation,
    HeartbeatEntropy,
    HeartbeatChallengeMismatch,
    MissingPipe,
    ReaderStart(io::ErrorKind),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct AttemptFailure {
    pub cause: AttemptCause,
    pub revocation_error: Option<ProofError>,
    pub cleanup_error: Option<io::ErrorKind>,
}

#[derive(Debug)]
pub struct CancelOutcome {
    pub revocation: Result<(), ProofError>,
    pub child: io::Result<ExitStatus>,
}

/// One-shot diagnostic verdict and explicit shutdown evidence.
/// Success requires both direct-child reap and a joined reader.
#[derive(Debug)]
pub struct OwnedPipeOutcome {
    pub verdict: Result<(), AttemptFailure>,
    pub child: Result<ExitStatus, io::ErrorKind>,
    pub reader: Option<ReaderStop>,
    pub observed_heartbeats: usize,
}

struct OwnedProofIo {
    frames: Receiver<ReadResult>,
    pulse: Option<SyncSender<[u8; CHALLENGE_PACKET_BYTES]>>,
    release: Sender<[u8; CHALLENGE_PACKET_BYTES]>,
    handoff: Receiver<Result<(ChildStdin, ChildStdout), io::ErrorKind>>,
    reader: JoinHandle<()>,
}

fn stop_child(
    child: &mut OwnedChild,
    cause: AttemptCause,
    revocation_error: Option<ProofError>,
) -> AttemptFailure {
    AttemptFailure {
        cause,
        revocation_error,
        cleanup_error: child.terminate_and_reap().err().map(|error| error.kind()),
    }
}

// @dev-id NOVA10-RUNTIME-042
// @purpose Proof basarisi ile process ve reader cleanup sonucunu birlestirir.
// @reason Basarili MAC tek basina tamamlanmis yasam dongusu degildir.
// @contract Preserve the first failure; never grant execution authority.
fn completion_verdict(
    verdict: Result<(), AttemptFailure>,
    cleanup_error: Option<io::ErrorKind>,
    reader: ReaderStop,
) -> Result<(), AttemptFailure> {
    verdict?;
    if let Some(error) = cleanup_error {
        return Err(AttemptFailure {
            cause: AttemptCause::ObservationCleanup,
            revocation_error: None,
            cleanup_error: Some(error),
        });
    }
    if reader != ReaderStop::Joined {
        return Err(AttemptFailure {
            cause: AttemptCause::ReaderCleanup(reader),
            revocation_error: None,
            cleanup_error: None,
        });
    }
    Ok(())
}

fn finish_owned_io(
    child: &mut OwnedChild,
    io: OwnedProofIo,
    verdict: Result<(), AttemptFailure>,
    observed_heartbeats: usize,
) -> OwnedPipeOutcome {
    drop(io.frames);
    drop(io.pulse);
    drop(io.release);
    drop(io.handoff);
    let child = child.terminate_and_reap().map_err(|error| error.kind());
    let mut reader = Some(io.reader);
    let reader = join_reader_with_budget(&mut reader);
    let verdict = completion_verdict(verdict, child.as_ref().err().copied(), reader);
    OwnedPipeOutcome {
        verdict,
        child,
        reader: Some(reader),
        observed_heartbeats,
    }
}

fn matches_heartbeat_challenge(frame: &[u8], nonce: &Field) -> bool {
    let id: String = nonce.iter().map(|byte| format!("{byte:02x}")).collect();
    let expected = format!("{}\nHEARTBEAT\n{id}\n", nova10_core::PROTOCOL_VERSION);
    nova10_ipc::decode_frame(frame).is_ok_and(|body| body == expected)
}

fn diagnostic_binding(snapshot: &ProcessSnapshot, session: Field) -> Field {
    let mut hasher = Sha256::new();
    hasher.update(DOMAIN);
    hasher.update(snapshot.diagnostic_context());
    hasher.update(session);
    hasher.finalize().into()
}

// A verified session can keep the original child without retaining a
// mutable borrow of the single-use proof registry.
enum ProofChild<'child> {
    Borrowed(&'child mut OwnedChild),
    Owned(OwnedChild),
}

impl ProofChild<'_> {
    fn child_mut(&mut self) -> &mut OwnedChild {
        match self {
            Self::Borrowed(child) => child,
            Self::Owned(child) => child,
        }
    }
}

/// Owns or borrows the original child and borrows the registry for one proof.
/// Explicit cancellation reports cleanup; Drop is only best effort.
/// A successful observation consumes the attempt and releases the registry.
#[must_use]
pub struct ProcessProofAttempt<'registry, 'child> {
    registry: &'registry mut ProofRegistry,
    child: Option<ProofChild<'child>>,
    snapshot: ProcessSnapshot,
    session: Field,
    challenge: Field,
    binding: Field,
    issued_at: Instant,
    lifetime: Duration,
    pending: bool,
}

impl<'registry, 'child> ProcessProofAttempt<'registry, 'child> {
    // @dev-id NOVA10-RUNTIME-013
    // @purpose Ayni owned child ve registry uzerinde proof denemesi baslatir.
    // @reason Host disinda secilen process baglami kullanilmamali.
    // @contract Diagnostic only; trusted bootstrap and real peer binding remain open.
    pub fn begin(
        registry: &'registry mut ProofRegistry,
        child: &'child mut OwnedChild,
        session: Field,
        challenge: Field,
        key: LaunchKey,
        lifetime: Duration,
    ) -> Result<Self, AttemptFailure> {
        Self::begin_with_child(
            registry,
            ProofChild::Borrowed(child),
            session,
            challenge,
            key,
            lifetime,
        )
    }

    fn begin_with_child(
        registry: &'registry mut ProofRegistry,
        mut custody: ProofChild<'child>,
        session: Field,
        challenge: Field,
        key: LaunchKey,
        lifetime: Duration,
    ) -> Result<Self, AttemptFailure> {
        let child = custody.child_mut();
        let snapshot = identity::capture(child)
            .map_err(|error| stop_child(child, AttemptCause::Identity(error), None))?;
        let binding = diagnostic_binding(&snapshot, session);
        let transcript = HelloTranscript::new(session, challenge, binding)
            .map_err(|error| stop_child(child, AttemptCause::Transcript(error), None))?;
        let issued_at = Instant::now();
        registry
            .issue(issued_at, transcript, key, lifetime)
            .map_err(|error| stop_child(child, AttemptCause::Proof(error), None))?;
        Ok(Self {
            registry,
            child: Some(custody),
            snapshot,
            session,
            challenge,
            binding,
            issued_at,
            lifetime,
            pending: true,
        })
    }

    // @dev-id NOVA10-RUNTIME-SESSION-002
    // @purpose Transfer only verified child custody and integrity into observation.
    // @contract The consumed proof registry is not borrowed by the live session.
    fn into_observation(mut self, integrity: ObservationIntegrity) -> ProcessObservation<'child> {
        debug_assert!(!self.pending);
        ProcessObservation {
            child: self.child.take().expect("verified proof child"),
            snapshot: self.snapshot,
            integrity,
        }
    }

    /// Public diagnostic context for the trusted host bootstrap.
    pub fn binding(&self) -> Field {
        self.binding
    }

    // @dev-id NOVA10-RUNTIME-014
    // @purpose MAC verdict oncesi ve sonrasi ayni child instance kontrolu.
    // @reason Process exit veya identity mismatch proof basarisina donusmemeli.
    // @contract One attempt only; success is not execution authority.
    pub fn verify(mut self, proof: &[u8]) -> Result<(), AttemptFailure> {
        self.verify_inner(proof)
    }

    fn verify_inner(&mut self, proof: &[u8]) -> Result<(), AttemptFailure> {
        self.verify_with(proof, ProofRegistry::verify_once)
    }

    fn verify_with<T>(
        &mut self,
        proof: &[u8],
        verify: impl FnOnce(&mut ProofRegistry, Instant, Field, &[u8]) -> Result<T, ProofError>,
    ) -> Result<T, AttemptFailure> {
        if let Err(error) = identity::verify(
            self.child.as_mut().expect("proof child").child_mut(),
            &self.snapshot,
        ) {
            return Err(self.abort(AttemptCause::Identity(error)));
        }
        let result = verify(self.registry, Instant::now(), self.session, proof);
        self.pending = false;
        let value = result.map_err(|error| {
            stop_child(
                self.child.as_mut().expect("proof child").child_mut(),
                AttemptCause::Proof(error),
                None,
            )
        })?;
        if let Err(error) = identity::verify(
            self.child.as_mut().expect("proof child").child_mut(),
            &self.snapshot,
        ) {
            drop(value);
            return Err(stop_child(
                self.child.as_mut().expect("proof child").child_mut(),
                AttemptCause::Identity(error),
                None,
            ));
        }
        Ok(value)
    }

    // @dev-id NOVA10-RUNTIME-018
    // @purpose Proof sonrasi ayni child uzerinde sinirli heartbeat gozlemi.
    // @reason Yeni process veya registry secimi proof baglamini bozmamali.
    // @contract Trusted host fixture inputs; no transport admission.
    pub fn verify_for_observation(
        mut self,
        proof: &[u8],
    ) -> Result<ProcessObservation<'child>, AttemptFailure> {
        let integrity = self.verify_with(proof, ProofRegistry::verify_once_for_observation)?;
        Ok(self.into_observation(integrity))
    }

    // @dev-id NOVA10-RUNTIME-015
    // @purpose Proof frame hatalarini terminal session reddine donusturur.
    // @reason Bozuk mesajlar anahtar tekrarina veya canli child birakmaya izin vermemeli.
    // @contract Proof-only frame, not a peer-attested transport.
    pub fn verify_frame(mut self, frame: &[u8]) -> Result<(), AttemptFailure> {
        self.verify_frame_inner(frame)
    }

    fn verify_frame_inner(&mut self, frame: &[u8]) -> Result<(), AttemptFailure> {
        self.verify_frame_with(frame, ProofRegistry::verify_once)
    }

    fn verify_frame_with<T>(
        &mut self,
        frame: &[u8],
        verify: impl FnOnce(&mut ProofRegistry, Instant, Field, &[u8]) -> Result<T, ProofError>,
    ) -> Result<T, AttemptFailure> {
        match decode_worker_proof(frame) {
            Ok((session, tag)) if session == self.session => self.verify_with(&tag, verify),
            result => {
                let cause = match result {
                    Ok(_) => AttemptCause::SessionMismatch,
                    Err(error) => AttemptCause::Wire(error),
                };
                let revocation = self.revoke().err();
                Err(stop_child(
                    self.child.as_mut().expect("proof child").child_mut(),
                    cause,
                    revocation,
                ))
            }
        }
    }

    // @dev-id NOVA10-RUNTIME-016
    // @purpose Sinirli frame bekleme ve terminal transport hata politikasi.
    // @reason Sessiz veya kopan worker proof suresini atlatmamali.
    // @contract Trusted host reader; no OS read cancellation or pipe attestation.
    pub fn wait_for_frame(mut self, frames: &Receiver<ReadResult>) -> Result<(), AttemptFailure> {
        self.wait_for_frame_inner(frames)
    }

    fn wait_for_frame_inner(
        &mut self,
        frames: &Receiver<ReadResult>,
    ) -> Result<(), AttemptFailure> {
        let frame = self.receive_proof_frame(frames)?;
        self.verify_frame_inner(&frame)
    }

    fn receive_proof_frame(
        &mut self,
        frames: &Receiver<ReadResult>,
    ) -> Result<Vec<u8>, AttemptFailure> {
        loop {
            let remaining = self.lifetime.saturating_sub(self.issued_at.elapsed());
            if remaining.is_zero() {
                return Err(self.abort(AttemptCause::ProofTimeout));
            }
            if let Err(error) = identity::verify(
                self.child.as_mut().expect("proof child").child_mut(),
                &self.snapshot,
            ) {
                return Err(self.abort(AttemptCause::Identity(error)));
            }
            match frames.recv_timeout(TICK_INTERVAL.min(remaining)) {
                Ok(Ok(Some(frame))) => {
                    if self.issued_at.elapsed() >= self.lifetime {
                        return Err(self.abort(AttemptCause::ProofTimeout));
                    }
                    return Ok(frame);
                }
                Ok(Ok(None)) => return Err(self.abort(AttemptCause::TransportEof)),
                Ok(Err(error)) => return Err(self.abort(AttemptCause::Transport(error))),
                Err(RecvTimeoutError::Disconnected) => {
                    return Err(self.abort(AttemptCause::TransportDisconnected))
                }
                Err(RecvTimeoutError::Timeout) => {}
            }
        }
    }

    // @dev-id NOVA10-RUNTIME-017
    // @purpose Original child pipe'lari ile tek seferlik proof alisverisi.
    // @reason Disaridan verilen receiver veya stream child'a bagli olmayabilir.
    // @contract Trusted fresh child; always close after diagnostic verdict.
    pub fn exchange_owned(mut self, key: Zeroizing<Vec<u8>>) -> OwnedPipeOutcome {
        let io = match self.start_owned_io(key, 1, false) {
            Ok(io) => io,
            Err(cause) => return self.setup_failed(cause),
        };
        let verdict = self.wait_for_frame_inner(&io.frames);
        finish_owned_io(
            self.child.as_mut().expect("proof child").child_mut(),
            io,
            verdict,
            0,
        )
    }

    // @dev-id NOVA10-RUNTIME-020
    // @purpose Ayni original pipe uzerinde proof ve sinirli heartbeat alisverisi.
    // @reason Host-supplied frame yerine sahip olunan stream kullanilmali.
    // @contract Diagnostic only; exactly two heartbeats, then close.
    pub fn exchange_owned_observation(self, key: Zeroizing<Vec<u8>>) -> OwnedPipeOutcome {
        self.exchange_observation(key, DIAGNOSTIC_HEARTBEATS)
    }

    // @dev-id NOVA10-RUNTIME-CHALLENGE-001
    // @purpose Require a fresh host challenge for each observed heartbeat.
    // @reason Buffered heartbeats do not demonstrate response to the current host request.
    // @contract Bounded diagnostic exchange on original pipes; no task dispatch.
    pub fn exchange_owned_challenged_observation(
        self,
        key: Zeroizing<Vec<u8>>,
        heartbeat_count: usize,
    ) -> OwnedPipeOutcome {
        let mut session = match self.open_challenged_session(key, heartbeat_count) {
            Ok(session) => session,
            Err(outcome) => return outcome,
        };
        for _ in 0..heartbeat_count {
            if session.pulse().is_err() {
                break;
            }
        }
        session.finish()
    }

    // @dev-id NOVA10-RUNTIME-SESSION-001
    // @purpose Keep original proof pipes and the same child between host-driven pulses.
    // @contract Bounded observation only; host drives tick; verified session owns or borrows child.
    // @dev-id NOVA10-RUNTIME-STARTUP-001
    // @purpose Verify the actual normal worker on its original pipes before
    // returning the original pipes and separate runtime liveness verifier.
    // @contract Borrowed child only; bounded startup IO, no execution admission.
    pub(crate) fn confirm_startup(
        mut self,
        key: Zeroizing<Vec<u8>>,
    ) -> Result<(ChildStdin, ChildStdout, RuntimeIntegrity, ProcessSnapshot), AttemptFailure> {
        let io = match self.start_owned_io(key, 1, false) {
            Ok(io) => io,
            Err(cause) => return Err(self.abort(cause)),
        };
        let failure = |cause| AttemptFailure {
            cause,
            revocation_error: None,
            cleanup_error: None,
        };
        let verified = (|| {
            let frame = self.receive_proof_frame(&io.frames)?;
            let integrity =
                self.verify_frame_with(&frame, ProofRegistry::verify_once_for_observation)?;
            let mut nonce = [0; AUTH_FIELD_BYTES];
            if getrandom::fill(&mut nonce).is_err() {
                return Err(failure(AttemptCause::HeartbeatEntropy));
            }
            let (packet, peer) = integrity
                .runtime_confirmation(Instant::now(), &nonce)
                .map_err(|error| failure(AttemptCause::Integrity(error)))?;
            let remaining = self.lifetime.saturating_sub(self.issued_at.elapsed());
            if remaining.is_zero() {
                return Err(failure(AttemptCause::ProofTimeout));
            }
            io.release
                .send(packet)
                .map_err(|_| failure(AttemptCause::TransportDisconnected))?;
            let pipes = io
                .handoff
                .recv_timeout(remaining)
                .map_err(|error| {
                    failure(match error {
                        RecvTimeoutError::Timeout => AttemptCause::ProofTimeout,
                        RecvTimeoutError::Disconnected => AttemptCause::TransportDisconnected,
                    })
                })?
                .map_err(|kind| failure(AttemptCause::Transport(StreamError::Io(kind))))?;
            if self.issued_at.elapsed() >= self.lifetime {
                return Err(failure(AttemptCause::ProofTimeout));
            }
            identity::verify(
                self.child.as_mut().expect("proof child").child_mut(),
                &self.snapshot,
            )
            .map_err(|error| failure(AttemptCause::Identity(error)))?;
            Ok((pipes, peer))
        })();
        match verified {
            Err(original) => {
                let child = self.child.as_mut().expect("proof child").child_mut();
                let outcome = finish_owned_io(child, io, Err(original), 0);
                let mut result = outcome.verdict.expect_err("startup failed");
                result.cleanup_error = outcome.child.err().or(result.cleanup_error);
                Err(result)
            }
            Ok((pipes, peer)) => {
                let mut reader = Some(io.reader);
                let joined = join_reader_with_budget(&mut reader);
                if joined != ReaderStop::Joined {
                    drop(pipes);
                    return Err(stop_child(
                        self.child.as_mut().expect("proof child").child_mut(),
                        AttemptCause::ReaderCleanup(joined),
                        None,
                    ));
                }
                Ok((pipes.0, pipes.1, peer, self.snapshot))
            }
        }
    }

    pub fn open_challenged_session(
        mut self,
        key: Zeroizing<Vec<u8>>,
        heartbeat_count: usize,
    ) -> Result<ChallengedPipeSession<'child>, OwnedPipeOutcome> {
        if !(1..=MAX_CHALLENGED_HEARTBEATS).contains(&heartbeat_count) {
            return Err(self.setup_failed(AttemptCause::InvalidHeartbeatBudget));
        }
        let io = match self.start_owned_io(key, 1 + heartbeat_count, true) {
            Ok(io) => io,
            Err(cause) => return Err(self.setup_failed(cause)),
        };
        let integrity = self.receive_proof_frame(&io.frames).and_then(|frame| {
            self.verify_frame_with(&frame, ProofRegistry::verify_once_for_observation)
        });
        match integrity {
            Err(failure) => Err(finish_owned_io(
                self.child.as_mut().expect("proof child").child_mut(),
                io,
                Err(failure),
                0,
            )),
            Ok(integrity) => Ok(ChallengedPipeSession {
                observation: self.into_observation(integrity),
                io: Some(io),
                budget: heartbeat_count,
                accepted: 0,
                failure: None,
            }),
        }
    }

    fn exchange_observation(
        mut self,
        key: Zeroizing<Vec<u8>>,
        heartbeat_count: usize,
    ) -> OwnedPipeOutcome {
        let io = match self.start_owned_io(key, 1 + heartbeat_count, false) {
            Ok(io) => io,
            Err(cause) => return self.setup_failed(cause),
        };
        let integrity = self.receive_proof_frame(&io.frames).and_then(|frame| {
            self.verify_frame_with(&frame, ProofRegistry::verify_once_for_observation)
        });
        match integrity {
            Err(failure) => finish_owned_io(
                self.child.as_mut().expect("proof child").child_mut(),
                io,
                Err(failure),
                0,
            ),
            Ok(integrity) => {
                let mut observation = self.into_observation(integrity);
                let mut accepted = 0;
                let verdict = (|| {
                    for _ in 0..heartbeat_count {
                        observation.wait_for_heartbeat(&io.frames, None)?;
                        accepted += 1;
                    }
                    Ok(())
                })();
                observation.integrity.close();
                finish_owned_io(observation.child.child_mut(), io, verdict, accepted)
            }
        }
    }

    fn setup_failed(&mut self, cause: AttemptCause) -> OwnedPipeOutcome {
        let failure = self.abort(cause);
        OwnedPipeOutcome {
            verdict: Err(failure),
            child: self
                .child
                .as_mut()
                .expect("proof child")
                .child_mut()
                .terminate_and_reap()
                .map_err(|error| error.kind()),
            reader: None,
            observed_heartbeats: 0,
        }
    }

    fn start_owned_io(
        &mut self,
        key: Zeroizing<Vec<u8>>,
        frame_count: usize,
        challenged: bool,
    ) -> Result<OwnedProofIo, AttemptCause> {
        if key.len() != AUTH_FIELD_BYTES || key.iter().all(|&byte| byte == 0) {
            return Err(AttemptCause::InvalidBootstrapKey);
        }
        if self.issued_at.elapsed() >= self.lifetime {
            return Err(AttemptCause::ProofTimeout);
        }
        identity::verify(
            self.child.as_mut().expect("proof child").child_mut(),
            &self.snapshot,
        )
        .map_err(AttemptCause::Identity)?;
        let (mut input, mut output) = self
            .child
            .as_mut()
            .expect("proof child")
            .child_mut()
            .take_proof_pipes()
            .ok_or(AttemptCause::MissingPipe)?;
        let mut packet = Zeroizing::new(vec![0; BOOTSTRAP_BYTES]);
        packet[..AUTH_FIELD_BYTES].copy_from_slice(&key);
        packet[AUTH_FIELD_BYTES..2 * AUTH_FIELD_BYTES].copy_from_slice(&self.session);
        packet[2 * AUTH_FIELD_BYTES..3 * AUTH_FIELD_BYTES].copy_from_slice(&self.challenge);
        packet[3 * AUTH_FIELD_BYTES..].copy_from_slice(&self.binding);
        drop(key);
        let (sender, frames) = mpsc::sync_channel(1);
        let (pulse, next_pulse) = mpsc::sync_channel::<[u8; CHALLENGE_PACKET_BYTES]>(1);
        let (release, hold) = mpsc::channel::<[u8; CHALLENGE_PACKET_BYTES]>();
        let (handoff_sender, handoff) = mpsc::channel();
        let reader = thread::Builder::new()
            .spawn(move || {
                let sent = input.write_all(&packet).and_then(|()| input.flush());
                drop(packet);
                if let Err(error) = sent {
                    let _ = sender.send(Err(StreamError::Io(error.kind())));
                    return;
                }
                {
                    let mut reader = FrameReader::new(&mut output);
                    for index in 0..frame_count {
                        if challenged && index > 0 {
                            let Ok(challenge_packet) = next_pulse.recv() else {
                                break;
                            };
                            if let Err(error) = input
                                .write_all(&challenge_packet)
                                .and_then(|()| input.flush())
                            {
                                let _ = sender.send(Err(StreamError::Io(error.kind())));
                                break;
                            }
                        }
                        let result = reader.read_frame();
                        let terminal = !matches!(&result, Ok(Some(_)));
                        if sender.send(result).is_err() || terminal {
                            break;
                        }
                    }
                }
                // Diagnostic finish drops the sender. Normal startup returns
                // both original endpoints after the signed confirmation.
                if let Ok(confirmation) = hold.recv() {
                    let result = input
                        .write_all(&confirmation)
                        .and_then(|()| input.flush())
                        .map(|()| (input, output))
                        .map_err(|error| error.kind());
                    let _ = handoff_sender.send(result);
                }
            })
            .map_err(|error| AttemptCause::ReaderStart(error.kind()))?;
        Ok(OwnedProofIo {
            frames,
            pulse: challenged.then_some(pulse),
            release,
            handoff,
            reader,
        })
    }

    fn abort(&mut self, cause: AttemptCause) -> AttemptFailure {
        let revocation = self.revoke().err();
        stop_child(
            self.child.as_mut().expect("proof child").child_mut(),
            cause,
            revocation,
        )
    }

    fn revoke(&mut self) -> Result<(), ProofError> {
        self.pending = false;
        self.registry.cancel(Instant::now(), self.session)
    }

    pub fn cancel(mut self) -> CancelOutcome {
        CancelOutcome {
            revocation: self.revoke(),
            child: self
                .child
                .as_mut()
                .expect("proof child")
                .child_mut()
                .terminate_and_reap(),
        }
    }
}

impl<'registry> ProcessProofAttempt<'registry, 'static> {
    /// Adopt a trusted direct child for a bounded diagnostic session.
    /// On a successful observation, custody moves into the session. On
    /// failure or a proof-only verdict the owned child is cleaned up.
    pub fn begin_owned(
        registry: &'registry mut ProofRegistry,
        child: OwnedChild,
        session: Field,
        challenge: Field,
        key: LaunchKey,
        lifetime: Duration,
    ) -> Result<Self, AttemptFailure> {
        Self::begin_with_child(
            registry,
            ProofChild::Owned(child),
            session,
            challenge,
            key,
            lifetime,
        )
    }
}

impl Drop for ProcessProofAttempt<'_, '_> {
    fn drop(&mut self) {
        if self.pending {
            let _ = self.revoke();
            if let Some(child) = self.child.as_mut() {
                let _ = child.child_mut().terminate_and_reap();
            }
        }
    }
}

/// Host-driven diagnostic continuation of the same consumed proof.
/// Retains original child custody, not the consumed proof registry.
/// Does not attest the transport or dispatch tasks.
/// Drop attempts direct-child cleanup.
#[must_use]
pub struct ProcessObservation<'a> {
    child: ProofChild<'a>,
    snapshot: ProcessSnapshot,
    integrity: ObservationIntegrity,
}

impl ProcessObservation<'_> {
    fn stop(&mut self, cause: AttemptCause) -> AttemptFailure {
        self.integrity.close();
        stop_child(self.child.child_mut(), cause, None)
    }

    // @dev-id NOVA10-RUNTIME-019
    // @purpose Oturum anahtari, monotonic deadline ve process continuity kontrolu.
    // @reason Sessiz veya sonlanmis child canli oturum olarak kalmamali.
    // @contract Host drives tick; no automatic timer or descendant cleanup.
    pub fn tick(&mut self) -> Result<(), AttemptFailure> {
        if let Err(error) = self.integrity.tick(Instant::now()) {
            return Err(self.stop(AttemptCause::Integrity(error)));
        }
        if let Err(error) = identity::verify(self.child.child_mut(), &self.snapshot) {
            return Err(self.stop(AttemptCause::Identity(error)));
        }
        Ok(())
    }

    pub fn verify_heartbeat(
        &mut self,
        sequence: u64,
        frame: &[u8],
        tag: &[u8],
    ) -> Result<(), AttemptFailure> {
        self.tick()?;
        let result = self
            .integrity
            .verify_heartbeat(Instant::now(), sequence, frame, tag);
        if let Err(error) = result {
            return Err(self.stop(AttemptCause::Integrity(error)));
        }
        if let Err(error) = identity::verify(self.child.child_mut(), &self.snapshot) {
            return Err(self.stop(AttemptCause::Identity(error)));
        }
        if self.integrity.is_closed() {
            self.shutdown().map_err(|error| AttemptFailure {
                cause: AttemptCause::ObservationCleanup,
                revocation_error: None,
                cleanup_error: Some(error.kind()),
            })?;
        }
        Ok(())
    }

    fn wait_for_heartbeat(
        &mut self,
        frames: &Receiver<ReadResult>,
        nonce: Option<Field>,
    ) -> Result<(), AttemptFailure> {
        loop {
            self.tick()?;
            match frames.recv_timeout(TICK_INTERVAL) {
                Ok(Ok(Some(frame))) => {
                    let record = decode_observation_frame(&frame)
                        .map_err(|error| self.stop(AttemptCause::ObservationWire(error)))?;
                    if let Some(nonce) = nonce {
                        if !matches_heartbeat_challenge(&record.frame, &nonce) {
                            return Err(self.stop(AttemptCause::HeartbeatChallengeMismatch));
                        }
                    }
                    return self.verify_heartbeat(record.sequence, &record.frame, &record.tag);
                }
                Ok(Ok(None)) => return Err(self.stop(AttemptCause::TransportEof)),
                Ok(Err(error)) => return Err(self.stop(AttemptCause::Transport(error))),
                Err(RecvTimeoutError::Disconnected) => {
                    return Err(self.stop(AttemptCause::TransportDisconnected))
                }
                Err(RecvTimeoutError::Timeout) => {}
            }
        }
    }

    /// Explicit shutdown evidence; safe to retry if cleanup fails.
    pub fn shutdown(&mut self) -> io::Result<ExitStatus> {
        self.integrity.close();
        self.child.child_mut().terminate_and_reap()
    }
}

impl Drop for ProcessObservation<'_> {
    fn drop(&mut self) {
        let _ = self.shutdown();
    }
}

/// A host-driven bounded observation session on the original child pipes.
/// The caller can perform other work between pulses, but must drive tick
/// within the existing idle/lifetime limits. No RPC admission or task API.
#[must_use]
pub struct ChallengedPipeSession<'a> {
    observation: ProcessObservation<'a>,
    io: Option<OwnedProofIo>,
    budget: usize,
    accepted: usize,
    failure: Option<AttemptFailure>,
}

impl ChallengedPipeSession<'_> {
    pub fn observed_heartbeats(&self) -> usize {
        self.accepted
    }

    pub fn tick(&mut self) -> Result<(), AttemptFailure> {
        if let Some(failure) = self.failure {
            return Err(failure);
        }
        let result = self.observation.tick();
        if let Err(failure) = result {
            self.failure = Some(failure);
        }
        result
    }

    pub fn pulse(&mut self) -> Result<(), AttemptFailure> {
        self.tick()?;
        let result = self.pulse_inner();
        if let Err(failure) = result {
            self.failure = Some(failure);
        }
        result
    }

    fn pulse_inner(&mut self) -> Result<(), AttemptFailure> {
        let observation = &mut self.observation;
        if self.accepted >= self.budget {
            return Err(observation.stop(AttemptCause::InvalidHeartbeatBudget));
        }
        let Some(io) = self.io.as_ref() else {
            return Err(observation.stop(AttemptCause::TransportDisconnected));
        };
        let Some(pulse) = io.pulse.as_ref() else {
            return Err(observation.stop(AttemptCause::TransportDisconnected));
        };
        let mut nonce = [0; AUTH_FIELD_BYTES];
        if getrandom::fill(&mut nonce).is_err() || nonce.iter().all(|&byte| byte == 0) {
            return Err(observation.stop(AttemptCause::HeartbeatEntropy));
        }
        let challenge_packet = observation
            .integrity
            .challenge_packet(Instant::now(), &nonce)
            .map_err(|error| observation.stop(AttemptCause::Integrity(error)))?;
        pulse
            .try_send(challenge_packet)
            .map_err(|_| observation.stop(AttemptCause::TransportDisconnected))?;
        observation.wait_for_heartbeat(&io.frames, Some(nonce))?;
        self.accepted += 1;
        Ok(())
    }

    /// Require all requested pulses and explicit cleanup before reporting success.
    pub fn finish(mut self) -> OwnedPipeOutcome {
        let verdict = if let Some(failure) = self.failure {
            Err(failure)
        } else if self.accepted != self.budget {
            Err(AttemptFailure {
                cause: AttemptCause::IncompleteHeartbeatObservation,
                revocation_error: None,
                cleanup_error: None,
            })
        } else {
            self.tick()
        };
        self.observation.integrity.close();
        // The option is only taken here or in Drop; finish consumes self.
        let io = self.io.take().expect("owned observation IO");
        finish_owned_io(
            self.observation.child.child_mut(),
            io,
            verdict,
            self.accepted,
        )
    }
}

impl Drop for ChallengedPipeSession<'_> {
    fn drop(&mut self) {
        if let Some(io) = self.io.take() {
            self.observation.integrity.close();
            let _ = finish_owned_io(
                self.observation.child.child_mut(),
                io,
                Err(self.failure.unwrap_or(AttemptFailure {
                    cause: AttemptCause::IncompleteHeartbeatObservation,
                    revocation_error: None,
                    cleanup_error: None,
                })),
                self.accepted,
            );
        }
    }
}

#[cfg(test)]
mod completion_tests {
    use super::*;

    #[test]
    fn challenge_requires_exact_heartbeat_body() {
        let nonce = [7; AUTH_FIELD_BYTES];
        let id = "07".repeat(AUTH_FIELD_BYTES);
        let correct = nova10_ipc::encode_frame(&format!("1\nHEARTBEAT\n{id}\n")).unwrap();
        let wrong = nova10_ipc::encode_frame(&format!(
            "1\nHEARTBEAT\n{}\n",
            "08".repeat(AUTH_FIELD_BYTES)
        ))
        .unwrap();
        let request = nova10_ipc::encode_frame(&format!("1\nREQUEST\n{id}\n")).unwrap();
        assert!(matches_heartbeat_challenge(&correct, &nonce));
        assert!(!matches_heartbeat_challenge(&wrong, &nonce));
        assert!(!matches_heartbeat_challenge(&request, &nonce));
    }

    #[test]
    fn successful_proof_requires_successful_cleanup() {
        assert_eq!(completion_verdict(Ok(()), None, ReaderStop::Joined), Ok(()));
        let cleanup_error = Some(io::ErrorKind::TimedOut);
        let failure = completion_verdict(Ok(()), cleanup_error, ReaderStop::Joined).unwrap_err();
        assert_eq!(failure.cause, AttemptCause::ObservationCleanup);
        assert_eq!(failure.cleanup_error, Some(io::ErrorKind::TimedOut));
        for reader in [ReaderStop::Panicked, ReaderStop::StillRunning] {
            assert_eq!(
                completion_verdict(Ok(()), None, reader).unwrap_err().cause,
                AttemptCause::ReaderCleanup(reader)
            );
        }
    }

    #[test]
    fn cleanup_does_not_replace_original_proof_failure() {
        let original = AttemptFailure {
            cause: AttemptCause::Integrity(IntegrityError::InvalidTag),
            revocation_error: None,
            cleanup_error: None,
        };
        assert_eq!(
            completion_verdict(
                Err(original),
                Some(io::ErrorKind::PermissionDenied),
                ReaderStop::StillRunning,
            ),
            Err(original)
        );
    }
}
