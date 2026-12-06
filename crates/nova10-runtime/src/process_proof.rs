// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/process_proof.rs
// Amac: Deneysel process instance ve MAC proof yasam dongusu
// Modul - Rust
// Version: 0.1.0
// Aciklama: Tek deneme, host-owned child borrow ve typed cleanup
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
    auth_wire::{decode_worker_proof, ProofWireError},
    stream::{FrameReader, StreamError},
};
use sha2::{Digest, Sha256};
use std::{
    io::{self, Write},
    process::ExitStatus,
    sync::mpsc::{self, Receiver, RecvTimeoutError, Sender},
    thread::{self, JoinHandle},
    time::{Duration, Instant},
};
use zeroize::Zeroizing;

type Field = [u8; AUTH_FIELD_BYTES];
type ReadResult = Result<Option<Vec<u8>>, StreamError>;
const BOOTSTRAP_BYTES: usize = AUTH_FIELD_BYTES * 4;
const DOMAIN: &[u8] = b"NOVA10/DIAGNOSTIC-PROCESS/2\0";
const TICK_INTERVAL: Duration = Duration::from_millis(20);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AttemptCause {
    Identity(IdentityError),
    Transcript(TranscriptError),
    Proof(ProofError),
    Wire(ProofWireError),
    SessionMismatch,
    Transport(StreamError),
    TransportEof,
    TransportDisconnected,
    ProofTimeout,
    InvalidBootstrapKey,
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
#[derive(Debug)]
pub struct OwnedPipeOutcome {
    pub verdict: Result<(), AttemptFailure>,
    pub child: Result<ExitStatus, io::ErrorKind>,
    pub reader: Option<ReaderStop>,
}

struct OwnedProofIo {
    frames: Receiver<ReadResult>,
    release: Sender<()>,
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

fn diagnostic_binding(snapshot: &ProcessSnapshot, session: Field) -> Field {
    let mut hasher = Sha256::new();
    hasher.update(DOMAIN);
    hasher.update(snapshot.diagnostic_context());
    hasher.update(session);
    hasher.finalize().into()
}

/// Borrows the same host-owned child and proof registry for one attempt.
/// Serializes attempts using this registry; does not own or attest the pipe.
/// Explicit cancellation reports cleanup; Drop is only best effort.
#[must_use]
pub struct ProcessProofAttempt<'a> {
    registry: &'a mut ProofRegistry,
    child: &'a mut OwnedChild,
    snapshot: ProcessSnapshot,
    session: Field,
    challenge: Field,
    binding: Field,
    issued_at: Instant,
    lifetime: Duration,
    pending: bool,
}

impl<'a> ProcessProofAttempt<'a> {
    // @dev-id NOVA10-RUNTIME-013
    // @purpose Ayni owned child ve registry uzerinde proof denemesi baslatir.
    // @reason Host disinda secilen process baglami kullanilmamali.
    // @contract Diagnostic only; trusted bootstrap and real peer binding remain open.
    pub fn begin(
        registry: &'a mut ProofRegistry,
        child: &'a mut OwnedChild,
        session: Field,
        challenge: Field,
        key: LaunchKey,
        lifetime: Duration,
    ) -> Result<Self, AttemptFailure> {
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
            child,
            snapshot,
            session,
            challenge,
            binding,
            issued_at,
            lifetime,
            pending: true,
        })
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
        if let Err(error) = identity::verify(self.child, &self.snapshot) {
            let revocation = self.revoke().err();
            return Err(stop_child(
                self.child,
                AttemptCause::Identity(error),
                revocation,
            ));
        }
        let result = self
            .registry
            .verify_once(Instant::now(), self.session, proof);
        self.pending = false;
        if let Err(error) = result {
            return Err(stop_child(self.child, AttemptCause::Proof(error), None));
        }
        identity::verify(self.child, &self.snapshot)
            .map_err(|error| stop_child(self.child, AttemptCause::Identity(error), None))
    }

    // @dev-id NOVA10-RUNTIME-015
    // @purpose Proof frame hatalarini terminal session reddine donusturur.
    // @reason Bozuk mesajlar anahtar tekrarina veya canli child birakmaya izin vermemeli.
    // @contract Proof-only frame, not a peer-attested transport.
    pub fn verify_frame(mut self, frame: &[u8]) -> Result<(), AttemptFailure> {
        self.verify_frame_inner(frame)
    }

    fn verify_frame_inner(&mut self, frame: &[u8]) -> Result<(), AttemptFailure> {
        match decode_worker_proof(frame) {
            Ok((session, tag)) if session == self.session => self.verify_inner(&tag),
            result => {
                let cause = match result {
                    Ok(_) => AttemptCause::SessionMismatch,
                    Err(error) => AttemptCause::Wire(error),
                };
                let revocation = self.revoke().err();
                Err(stop_child(self.child, cause, revocation))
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
        loop {
            let remaining = self.lifetime.saturating_sub(self.issued_at.elapsed());
            if remaining.is_zero() {
                return Err(self.abort(AttemptCause::ProofTimeout));
            }
            if let Err(error) = identity::verify(self.child, &self.snapshot) {
                return Err(self.abort(AttemptCause::Identity(error)));
            }
            match frames.recv_timeout(TICK_INTERVAL.min(remaining)) {
                Ok(Ok(Some(frame))) => {
                    if self.issued_at.elapsed() >= self.lifetime {
                        return Err(self.abort(AttemptCause::ProofTimeout));
                    }
                    return self.verify_frame_inner(&frame);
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
        let io = match self.start_owned_io(key) {
            Ok(io) => io,
            Err(cause) => {
                let failure = self.abort(cause);
                return OwnedPipeOutcome {
                    verdict: Err(failure),
                    child: self
                        .child
                        .terminate_and_reap()
                        .map_err(|error| error.kind()),
                    reader: None,
                };
            }
        };
        let verdict = self.wait_for_frame_inner(&io.frames);
        drop(io.frames);
        drop(io.release);
        let child = self
            .child
            .terminate_and_reap()
            .map_err(|error| error.kind());
        let mut reader = Some(io.reader);
        let reader = join_reader_with_budget(&mut reader);
        OwnedPipeOutcome {
            verdict,
            child,
            reader: Some(reader),
        }
    }

    fn start_owned_io(&mut self, key: Zeroizing<Vec<u8>>) -> Result<OwnedProofIo, AttemptCause> {
        if key.len() != AUTH_FIELD_BYTES || key.iter().all(|&byte| byte == 0) {
            return Err(AttemptCause::InvalidBootstrapKey);
        }
        if self.issued_at.elapsed() >= self.lifetime {
            return Err(AttemptCause::ProofTimeout);
        }
        identity::verify(self.child, &self.snapshot).map_err(AttemptCause::Identity)?;
        let (mut input, output) = self
            .child
            .take_proof_pipes()
            .ok_or(AttemptCause::MissingPipe)?;
        let mut packet = Zeroizing::new(vec![0; BOOTSTRAP_BYTES]);
        packet[..AUTH_FIELD_BYTES].copy_from_slice(&key);
        packet[AUTH_FIELD_BYTES..2 * AUTH_FIELD_BYTES].copy_from_slice(&self.session);
        packet[2 * AUTH_FIELD_BYTES..3 * AUTH_FIELD_BYTES].copy_from_slice(&self.challenge);
        packet[3 * AUTH_FIELD_BYTES..].copy_from_slice(&self.binding);
        drop(key);
        let (sender, frames) = mpsc::sync_channel(1);
        let (release, hold) = mpsc::channel();
        let reader = thread::Builder::new()
            .spawn(move || {
                let sent = input.write_all(&packet).and_then(|()| input.flush());
                drop(packet);
                let result = match sent {
                    Ok(()) => FrameReader::new(output).read_frame(),
                    Err(error) => Err(StreamError::Io(error.kind())),
                };
                if sender.send(result).is_ok() {
                    // Keep stdin open until the host finishes its live checks.
                    let _ = hold.recv();
                }
                drop(input);
            })
            .map_err(|error| AttemptCause::ReaderStart(error.kind()))?;
        Ok(OwnedProofIo {
            frames,
            release,
            reader,
        })
    }

    fn abort(&mut self, cause: AttemptCause) -> AttemptFailure {
        let revocation = self.revoke().err();
        stop_child(self.child, cause, revocation)
    }

    fn revoke(&mut self) -> Result<(), ProofError> {
        self.pending = false;
        self.registry.cancel(Instant::now(), self.session)
    }

    pub fn cancel(mut self) -> CancelOutcome {
        CancelOutcome {
            revocation: self.revoke(),
            child: self.child.terminate_and_reap(),
        }
    }
}

impl Drop for ProcessProofAttempt<'_> {
    fn drop(&mut self) {
        if self.pending {
            let _ = self.revoke();
            let _ = self.child.terminate_and_reap();
        }
    }
}
