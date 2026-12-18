// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/python_proof.rs
// Amac: Gercek Rust/Python proof uyumluluk testi
// Modul - Rust
// Version: 0.1.7
// Aciklama: Private pipe fixture, bounded wait ve tek kullanimli MAC verdict
// Bagimli Oldugu Katman: Runtime | IPC | Test

#![cfg(feature = "experimental-auth")]

use nova10_ipc::{
    auth_proof::{LaunchKey, ProofError, ProofRegistry},
    auth_transcript::HelloTranscript,
    auth_wire::decode_observation_frame,
    challenge::ChallengeError,
    decode_frame,
    message_integrity::IntegrityError,
    stream::{FrameReader, StreamError},
};
#[cfg(any(target_os = "linux", windows))]
use nova10_runtime::process_proof::{AttemptCause, ProcessProofAttempt};
use nova10_runtime::{
    child::OwnedChild,
    identity::{self, IdentityError},
};
use std::{
    env,
    io::Write,
    path::PathBuf,
    process::{Child, ChildStdin, Command, Stdio},
    sync::mpsc::{self, Receiver},
    thread,
    time::{Duration, Instant},
};
use zeroize::Zeroizing;

const WAIT: Duration = Duration::from_secs(10);
const PYTHON_ENV: &str = "NOVA10_TEST_PYTHON";
// Public synthetic data, not production credentials.
const KEY: [u8; 32] = [7; 32];
const BINDING: [u8; 32] = [3; 32];

type ReadResult = Result<Option<Vec<u8>>, StreamError>;

struct LiveFixture {
    owned: OwnedChild,
    input: ChildStdin,
    receiver: Receiver<ReadResult>,
    reader: thread::JoinHandle<()>,
}

fn spawn_child(mode: &str) -> Child {
    let python = PathBuf::from(env::var_os(PYTHON_ENV).expect("set absolute test Python path"));
    assert!(python.is_absolute() && python.is_file());
    let script = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("tests")
        .join("fixtures")
        .join("proof_worker.py");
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
    command.spawn().unwrap()
}

impl LiveFixture {
    fn spawn(mode: &str) -> Self {
        Self::spawn_for_frames(mode, 1)
    }

    fn spawn_for_frames(mode: &str, frame_count: usize) -> Self {
        let mut child = spawn_child(mode);
        let input = child.stdin.take().unwrap();
        let output = child.stdout.take().unwrap();
        let owned = OwnedChild::adopt(child);
        let (sender, receiver) = mpsc::sync_channel(1);
        let reader = thread::spawn(move || {
            let mut reader = FrameReader::new(output);
            for _ in 0..frame_count {
                let result = reader.read_frame();
                let terminal = !matches!(&result, Ok(Some(_)));
                if sender.send(result).is_err() || terminal {
                    break;
                }
            }
        });
        Self {
            owned,
            input,
            receiver,
            reader,
        }
    }

    fn exchange(&mut self, session: [u8; 32], challenge: [u8; 32], binding: [u8; 32]) -> Vec<u8> {
        exchange_parts(
            &mut self.input,
            &self.receiver,
            &KEY,
            session,
            challenge,
            binding,
        )
    }

    fn finish(mut self) {
        drop(self.input);
        drop(self.receiver);
        self.owned.terminate_and_reap().unwrap();
        self.reader.join().unwrap();
    }
}

fn exchange_parts(
    input: &mut ChildStdin,
    receiver: &Receiver<ReadResult>,
    key: &[u8],
    session: [u8; 32],
    challenge: [u8; 32],
    binding: [u8; 32],
) -> Vec<u8> {
    let frame = receive_proof_frame(input, receiver, key, session, challenge, binding);
    let body = decode_frame(&frame).unwrap();
    assert!(body.is_ascii() && body.len() <= 64 && body.len() % 2 == 0);
    body.as_bytes()
        .chunks_exact(2)
        .map(|pair| u8::from_str_radix(std::str::from_utf8(pair).unwrap(), 16).unwrap())
        .collect()
}

fn receive_proof_frame(
    input: &mut ChildStdin,
    receiver: &Receiver<ReadResult>,
    key: &[u8],
    session: [u8; 32],
    challenge: [u8; 32],
    binding: [u8; 32],
) -> Vec<u8> {
    send_bootstrap(input, key, session, challenge, binding);
    receiver.recv_timeout(WAIT).unwrap().unwrap().unwrap()
}

fn send_bootstrap(
    input: &mut ChildStdin,
    key: &[u8],
    session: [u8; 32],
    challenge: [u8; 32],
    binding: [u8; 32],
) {
    assert_eq!(key.len(), 32);
    let mut packet = Zeroizing::new(vec![0; 128]);
    packet[..32].copy_from_slice(key);
    packet[32..64].copy_from_slice(&session);
    packet[64..96].copy_from_slice(&challenge);
    packet[96..].copy_from_slice(&binding);
    input.write_all(&packet).unwrap();
    drop(packet);
}

fn python_proof(mode: &str, session: [u8; 32], challenge: [u8; 32]) -> Vec<u8> {
    let mut fixture = LiveFixture::spawn(mode);
    let proof = fixture.exchange(session, challenge, BINDING);
    fixture.finish();
    proof
}

fn issue(registry: &mut ProofRegistry, now: Instant, session: [u8; 32], challenge: [u8; 32]) {
    let transcript = HelloTranscript::new(session, challenge, BINDING).unwrap();
    let key = LaunchKey::from_owned(Zeroizing::new(KEY.to_vec())).unwrap();
    registry.issue(now, transcript, key, WAIT).unwrap();
}

#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn python_mac_matches_rust_and_cross_session_replay_fails() {
    let start = Instant::now();
    let mut registry = ProofRegistry::new(start);
    issue(&mut registry, start, [1; 32], [2; 32]);
    let proof = python_proof("valid", [1; 32], [2; 32]);
    let now = Instant::now();
    assert_eq!(registry.verify_once(now, [1; 32], &proof), Ok(()));
    issue(&mut registry, now, [4; 32], [5; 32]);
    assert_eq!(
        registry.verify_once(now, [4; 32], &proof),
        Err(ProofError::InvalidProof)
    );
    assert_eq!(
        registry.verify_once(now, [4; 32], &proof),
        Err(ProofError::Challenge(ChallengeError::UnknownOrConsumed))
    );
}

#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn python_wrong_role_context_tag_and_length_are_rejected() {
    let mut registry = ProofRegistry::new(Instant::now());
    for (index, mode) in ["wrong-role", "wrong-context", "bad-tag", "short"]
        .into_iter()
        .enumerate()
    {
        let session = [10 + index as u8 * 2; 32];
        let challenge = [11 + index as u8 * 2; 32];
        issue(&mut registry, Instant::now(), session, challenge);
        let proof = python_proof(mode, session, challenge);
        let now = Instant::now();
        assert_eq!(
            registry.verify_once(now, session, &proof),
            Err(ProofError::InvalidProof)
        );
        assert_eq!(
            registry.verify_once(now, session, &proof),
            Err(ProofError::Challenge(ChallengeError::UnknownOrConsumed))
        );
    }
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn live_snapshot_is_bound_to_proof_context() {
    use sha2::{Digest, Sha256};

    let mut fixture = LiveFixture::spawn("valid");
    let mut other = LiveFixture::spawn("valid");
    let snapshot = identity::capture(&mut fixture.owned).unwrap();
    let other_snapshot = identity::capture(&mut other.owned).unwrap();
    let session = [20; 32];
    let challenge = [21; 32];
    let digest = |context: [u8; 17]| -> [u8; 32] {
        let mut hasher = Sha256::new();
        hasher.update(b"NOVA10/DIAGNOSTIC-PROCESS/2\0");
        hasher.update(context);
        hasher.update(session);
        hasher.finalize().into()
    };
    let binding = digest(snapshot.diagnostic_context());
    let other_binding = digest(other_snapshot.diagnostic_context());
    assert_ne!(binding, other_binding);
    assert_eq!(
        identity::verify(&mut other.owned, &snapshot),
        Err(IdentityError::IdentityMismatch)
    );

    let now = Instant::now();
    let mut registry = ProofRegistry::new(now);
    let mut mismatched = ProofRegistry::new(now);
    let transcript = HelloTranscript::new(session, challenge, other_binding).unwrap();
    let key = LaunchKey::from_owned(Zeroizing::new(KEY.to_vec())).unwrap();
    mismatched.issue(now, transcript, key, WAIT).unwrap();
    let key = LaunchKey::from_owned(Zeroizing::new(KEY.to_vec())).unwrap();
    let attempt = ProcessProofAttempt::begin(
        &mut registry,
        &mut fixture.owned,
        session,
        challenge,
        key,
        WAIT,
    )
    .unwrap();
    assert_eq!(attempt.binding(), binding);
    let proof = exchange_parts(
        &mut fixture.input,
        &fixture.receiver,
        &KEY,
        session,
        challenge,
        binding,
    );
    assert_eq!(
        mismatched.verify_once(Instant::now(), session, &proof),
        Err(ProofError::InvalidProof)
    );
    assert_eq!(attempt.verify(&proof), Ok(()));
    identity::verify(&mut fixture.owned, &snapshot).unwrap();

    fixture.owned.terminate_and_reap().unwrap();
    assert_eq!(
        identity::verify(&mut fixture.owned, &snapshot),
        Err(IdentityError::ChildExited)
    );
    fixture.finish();
    other.finish();
}

#[cfg(not(any(target_os = "linux", windows)))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn unqualified_platform_rejects_process_snapshot() {
    let mut fixture = LiveFixture::spawn("valid");
    assert_eq!(
        identity::capture(&mut fixture.owned),
        Err(IdentityError::UnsupportedPlatform)
    );
    fixture.finish();
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn process_proof_failure_revokes_and_reaps_child() {
    let mut registry = ProofRegistry::new(Instant::now());
    let mut fixture = LiveFixture::spawn("bad-tag");
    let session = [30; 32];
    let challenge = [31; 32];
    let key = LaunchKey::from_owned(Zeroizing::new(KEY.to_vec())).unwrap();
    let attempt = ProcessProofAttempt::begin(
        &mut registry,
        &mut fixture.owned,
        session,
        challenge,
        key,
        WAIT,
    )
    .unwrap();
    let binding = attempt.binding();
    let proof = exchange_parts(
        &mut fixture.input,
        &fixture.receiver,
        &KEY,
        session,
        challenge,
        binding,
    );
    let failure = attempt.verify(&proof).unwrap_err();
    assert_eq!(failure.cause, AttemptCause::Proof(ProofError::InvalidProof));
    assert_eq!(failure.cleanup_error, None);
    assert_eq!(failure.revocation_error, None);
    assert!(fixture.owned.poll_exit().unwrap().is_some());
    assert_eq!(
        registry.verify_once(Instant::now(), session, &proof),
        Err(ProofError::Challenge(ChallengeError::UnknownOrConsumed))
    );
    fixture.finish();
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn abandoned_or_cancelled_process_proof_cannot_be_reused() {
    let mut registry = ProofRegistry::new(Instant::now());
    for (index, explicit) in [true, false].into_iter().enumerate() {
        let mut fixture = LiveFixture::spawn("valid");
        let session = [40 + index as u8 * 2; 32];
        let challenge = [41 + index as u8 * 2; 32];
        let key = LaunchKey::from_owned(Zeroizing::new(KEY.to_vec())).unwrap();
        let attempt = ProcessProofAttempt::begin(
            &mut registry,
            &mut fixture.owned,
            session,
            challenge,
            key,
            WAIT,
        )
        .unwrap();
        if explicit {
            let outcome = attempt.cancel();
            assert_eq!(outcome.revocation, Ok(()));
            assert!(outcome.child.is_ok());
        } else {
            drop(attempt);
        }
        assert!(fixture.owned.poll_exit().unwrap().is_some());
        assert_eq!(
            registry.verify_once(Instant::now(), session, &[0; 32]),
            Err(ProofError::Challenge(ChallengeError::UnknownOrConsumed))
        );
        fixture.finish();
    }
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn fresh_os_entropy_bootstrap_cannot_replay_previous_proof() {
    let mut registry = ProofRegistry::new(Instant::now());
    let mut previous: Option<Vec<u8>> = None;
    for _ in 0..2 {
        let mut fixture = LiveFixture::spawn("valid");
        let mut key = Zeroizing::new(vec![0; 32]);
        let mut session = [0; 32];
        let mut challenge = [0; 32];
        getrandom::fill(&mut key).expect("test OS entropy");
        getrandom::fill(&mut session).expect("test OS entropy");
        getrandom::fill(&mut challenge).expect("test OS entropy");

        // The fixture has one additional owned copy for private-pipe bootstrap.
        // Neither key nor bootstrap is printed, persisted or passed in argv/env.
        let launch_key = LaunchKey::from_owned(Zeroizing::new(key.to_vec())).unwrap();
        let attempt = ProcessProofAttempt::begin(
            &mut registry,
            &mut fixture.owned,
            session,
            challenge,
            launch_key,
            WAIT,
        )
        .unwrap();
        let binding = attempt.binding();
        let proof = exchange_parts(
            &mut fixture.input,
            &fixture.receiver,
            &key,
            session,
            challenge,
            binding,
        );
        drop(key);

        if let Some(old_proof) = previous.as_ref() {
            let failure = attempt.verify(old_proof).unwrap_err();
            assert_eq!(failure.cause, AttemptCause::Proof(ProofError::InvalidProof));
            assert_eq!(failure.cleanup_error, None);
            assert!(fixture.owned.poll_exit().unwrap().is_some());
            assert_eq!(
                registry.verify_once(Instant::now(), session, &proof),
                Err(ProofError::Challenge(ChallengeError::UnknownOrConsumed))
            );
        } else {
            assert_eq!(attempt.verify(&proof), Ok(()));
        }
        previous = Some(proof);
        fixture.finish();
    }
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn versioned_proof_frame_rejects_invalid_session_version_kind_and_length() {
    use nova10_ipc::auth_wire::ProofWireError;

    let mut registry = ProofRegistry::new(Instant::now());
    for (index, (mode, expected)) in [
        ("wire-valid", None),
        ("wire-session", Some(AttemptCause::SessionMismatch)),
        (
            "wire-version",
            Some(AttemptCause::Wire(ProofWireError::Version)),
        ),
        ("wire-kind", Some(AttemptCause::Wire(ProofWireError::Kind))),
        (
            "wire-short",
            Some(AttemptCause::Wire(ProofWireError::InvalidTag)),
        ),
    ]
    .into_iter()
    .enumerate()
    {
        let mut fixture = LiveFixture::spawn(mode);
        let session = [50 + index as u8 * 2; 32];
        let challenge = [51 + index as u8 * 2; 32];
        let key = LaunchKey::from_owned(Zeroizing::new(KEY.to_vec())).unwrap();
        let attempt = ProcessProofAttempt::begin(
            &mut registry,
            &mut fixture.owned,
            session,
            challenge,
            key,
            WAIT,
        )
        .unwrap();
        let binding = attempt.binding();
        send_bootstrap(&mut fixture.input, &KEY, session, challenge, binding);
        let result = attempt.wait_for_frame(&fixture.receiver);
        if let Some(cause) = expected {
            let failure = result.unwrap_err();
            assert_eq!(failure.cause, cause);
            assert_eq!(failure.cleanup_error, None);
            assert_eq!(failure.revocation_error, None);
            assert!(fixture.owned.poll_exit().unwrap().is_some());
        } else {
            assert_eq!(result, Ok(()));
        }
        assert_eq!(
            registry.verify_once(Instant::now(), session, &[0; 32]),
            Err(ProofError::Challenge(ChallengeError::UnknownOrConsumed))
        );
        fixture.finish();
    }
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn proof_wait_rejects_eof_truncation_and_silence() {
    let mut registry = ProofRegistry::new(Instant::now());
    for (index, (mode, cause, lifetime)) in [
        ("wire-eof", AttemptCause::TransportEof, WAIT),
        (
            "wire-truncated",
            AttemptCause::Transport(StreamError::Truncated),
            WAIT,
        ),
        (
            "wire-silent",
            AttemptCause::ProofTimeout,
            Duration::from_secs(1),
        ),
    ]
    .into_iter()
    .enumerate()
    {
        let mut fixture = LiveFixture::spawn(mode);
        let session = [70 + index as u8 * 2; 32];
        let challenge = [71 + index as u8 * 2; 32];
        let key = LaunchKey::from_owned(Zeroizing::new(KEY.to_vec())).unwrap();
        let attempt = ProcessProofAttempt::begin(
            &mut registry,
            &mut fixture.owned,
            session,
            challenge,
            key,
            lifetime,
        )
        .unwrap();
        let binding = attempt.binding();
        send_bootstrap(&mut fixture.input, &KEY, session, challenge, binding);
        let failure = attempt.wait_for_frame(&fixture.receiver).unwrap_err();
        assert_eq!(failure.cause, cause);
        assert_eq!(failure.revocation_error, None);
        assert_eq!(failure.cleanup_error, None);
        assert!(fixture.owned.poll_exit().unwrap().is_some());
        assert_eq!(
            registry.verify_once(Instant::now(), session, &[0; 32]),
            Err(ProofError::Challenge(ChallengeError::UnknownOrConsumed))
        );
        fixture.finish();
    }
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn proof_wait_rejects_disconnected_reader() {
    let mut fixture = LiveFixture::spawn("wire-silent");
    let mut registry = ProofRegistry::new(Instant::now());
    let session = [80; 32];
    let challenge = [81; 32];
    let key = LaunchKey::from_owned(Zeroizing::new(KEY.to_vec())).unwrap();
    let attempt = ProcessProofAttempt::begin(
        &mut registry,
        &mut fixture.owned,
        session,
        challenge,
        key,
        WAIT,
    )
    .unwrap();
    let (sender, receiver) = mpsc::sync_channel(1);
    drop(sender);
    let failure = attempt.wait_for_frame(&receiver).unwrap_err();
    assert_eq!(failure.cause, AttemptCause::TransportDisconnected);
    assert_eq!(failure.cleanup_error, None);
    assert_eq!(failure.revocation_error, None);
    assert!(fixture.owned.poll_exit().unwrap().is_some());
    assert_eq!(
        registry.verify_once(Instant::now(), session, &[0; 32]),
        Err(ProofError::Challenge(ChallengeError::UnknownOrConsumed))
    );
    fixture.finish();
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn owned_pipe_proof_uses_original_child_and_reports_cleanup() {
    use nova10_runtime::pipe_observer::ReaderStop;

    let mut registry = ProofRegistry::new(Instant::now());
    for (index, (mode, expected, lifetime)) in [
        ("wire-valid", None, WAIT),
        ("wire-session", Some(AttemptCause::SessionMismatch), WAIT),
        (
            "wire-silent",
            Some(AttemptCause::ProofTimeout),
            Duration::from_secs(1),
        ),
    ]
    .into_iter()
    .enumerate()
    {
        let mut owned = OwnedChild::adopt(spawn_child(mode));
        let session = [90 + index as u8 * 2; 32];
        let challenge = [91 + index as u8 * 2; 32];
        let mut key = Zeroizing::new(vec![0; 32]);
        getrandom::fill(&mut key).unwrap();
        let launch_key = LaunchKey::from_owned(Zeroizing::new(key.to_vec())).unwrap();
        let attempt = ProcessProofAttempt::begin(
            &mut registry,
            &mut owned,
            session,
            challenge,
            launch_key,
            lifetime,
        )
        .unwrap();
        let outcome = attempt.exchange_owned(key);
        assert!(outcome.child.is_ok());
        assert_eq!(outcome.reader, Some(ReaderStop::Joined));
        assert!(owned.poll_exit().unwrap().is_some());
        if let Some(cause) = expected {
            let failure = outcome.verdict.unwrap_err();
            assert_eq!(failure.cause, cause);
            assert_eq!(failure.cleanup_error, None);
            assert_eq!(failure.revocation_error, None);
        } else {
            assert_eq!(outcome.verdict, Ok(()));
        }
        assert_eq!(
            registry.verify_once(Instant::now(), session, &[0; 32]),
            Err(ProofError::Challenge(ChallengeError::UnknownOrConsumed))
        );
    }
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn owned_pipe_rejects_previously_detached_endpoint() {
    let mut child = spawn_child("wire-valid");
    let detached = child.stdout.take().unwrap();
    let mut owned = OwnedChild::adopt(child);
    let mut registry = ProofRegistry::new(Instant::now());
    let session = [100; 32];
    let key = LaunchKey::from_owned(Zeroizing::new(KEY.to_vec())).unwrap();
    let attempt =
        ProcessProofAttempt::begin(&mut registry, &mut owned, session, [101; 32], key, WAIT)
            .unwrap();
    let outcome = attempt.exchange_owned(Zeroizing::new(KEY.to_vec()));
    assert_eq!(
        outcome.verdict.unwrap_err().cause,
        AttemptCause::MissingPipe
    );
    assert!(outcome.child.is_ok());
    assert_eq!(outcome.reader, None);
    assert!(owned.poll_exit().unwrap().is_some());
    assert_eq!(
        registry.verify_once(Instant::now(), session, &[0; 32]),
        Err(ProofError::Challenge(ChallengeError::UnknownOrConsumed))
    );
    drop(detached);
}

#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn python_follow_on_integrity_rejects_replay_gap_tampering_and_requests() {
    let mut registry = ProofRegistry::new(Instant::now());
    for (index, (mode, expected)) in [
        ("integrity-valid", Ok(())),
        ("integrity-replay", Err(IntegrityError::SequenceMismatch)),
        ("integrity-gap", Err(IntegrityError::SequenceMismatch)),
        ("integrity-tamper", Err(IntegrityError::InvalidTag)),
        ("integrity-request", Err(IntegrityError::ForbiddenKind)),
        ("integrity-context", Err(IntegrityError::InvalidTag)),
    ]
    .into_iter()
    .enumerate()
    {
        let mut fixture = LiveFixture::spawn_for_frames(mode, 3);
        let session = [110 + index as u8 * 2; 32];
        let challenge = [111 + index as u8 * 2; 32];
        issue(&mut registry, Instant::now(), session, challenge);
        let proof = fixture.exchange(session, challenge, BINDING);
        let mut verifier = registry
            .verify_once_for_observation(Instant::now(), session, &proof)
            .unwrap();

        // Test-only synchronization, not a production host-authentication message.
        fixture.input.write_all(b"\x01").unwrap();
        let mut receive = || {
            let (sequence, inner, tag) = receive_integrity_record(&fixture.receiver);
            verifier.verify_heartbeat(Instant::now(), sequence, &inner, &tag)
        };
        assert_eq!(receive(), Ok(()));
        assert_eq!(receive(), expected);
        if expected.is_err() {
            assert_eq!(
                verifier.verify_heartbeat(Instant::now(), 3, &[], &[0; 32]),
                Err(IntegrityError::Closed)
            );
        }
        verifier.close();
        fixture.finish();
    }
}

fn receive_integrity_record(receiver: &Receiver<ReadResult>) -> (u64, Vec<u8>, [u8; 32]) {
    let frame = receiver.recv_timeout(WAIT).unwrap().unwrap().unwrap();
    let record = decode_observation_frame(&frame).unwrap();
    (record.sequence, record.frame, record.tag)
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn process_observation_reuses_proof_context_and_closes_child() {
    let mut registry = ProofRegistry::new(Instant::now());
    for (index, mode) in ["integrity-valid", "integrity-replay"]
        .into_iter()
        .enumerate()
    {
        let mut fixture = LiveFixture::spawn_for_frames(mode, 3);
        let session = [130 + index as u8 * 2; 32];
        let challenge = [131 + index as u8 * 2; 32];
        let key = LaunchKey::from_owned(Zeroizing::new(KEY.to_vec())).unwrap();
        let attempt = ProcessProofAttempt::begin(
            &mut registry,
            &mut fixture.owned,
            session,
            challenge,
            key,
            WAIT,
        )
        .unwrap();
        let binding = attempt.binding();
        let proof = exchange_parts(
            &mut fixture.input,
            &fixture.receiver,
            &KEY,
            session,
            challenge,
            binding,
        );
        let mut observation = attempt.verify_for_observation(&proof).unwrap();
        fixture.input.write_all(b"\x01").unwrap();
        let (sequence, frame, tag) = receive_integrity_record(&fixture.receiver);
        assert_eq!(observation.verify_heartbeat(sequence, &frame, &tag), Ok(()));
        let (sequence, frame, tag) = receive_integrity_record(&fixture.receiver);
        let result = observation.verify_heartbeat(sequence, &frame, &tag);
        if mode == "integrity-valid" {
            assert_eq!(result, Ok(()));
            assert!(observation.shutdown().is_ok());
        } else {
            let failure = result.unwrap_err();
            assert_eq!(
                failure.cause,
                AttemptCause::Integrity(IntegrityError::SequenceMismatch)
            );
            assert_eq!(failure.cleanup_error, None);
        }
        assert_eq!(
            observation.tick().unwrap_err().cause,
            AttemptCause::Integrity(IntegrityError::Closed)
        );
        drop(observation);
        assert!(fixture.owned.poll_exit().unwrap().is_some());
        assert_eq!(
            registry.verify_once(Instant::now(), session, &proof),
            Err(ProofError::Challenge(ChallengeError::UnknownOrConsumed))
        );
        fixture.finish();
    }
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn owned_observation_pipe_qualifies_full_diagnostic_exchange() {
    use nova10_runtime::pipe_observer::ReaderStop;

    let mut registry = ProofRegistry::new(Instant::now());
    for (index, (mode, expected)) in [
        ("owned-integrity-valid", None),
        (
            "owned-integrity-replay",
            Some(AttemptCause::Integrity(IntegrityError::SequenceMismatch)),
        ),
        (
            "owned-integrity-tamper",
            Some(AttemptCause::Integrity(IntegrityError::InvalidTag)),
        ),
        (
            "owned-integrity-request",
            Some(AttemptCause::Integrity(IntegrityError::ForbiddenKind)),
        ),
        (
            "owned-integrity-malformed",
            Some(AttemptCause::ObservationWire(
                nova10_ipc::auth_wire::ObservationWireError::InvalidSequence,
            )),
        ),
        (
            "owned-integrity-silent",
            Some(AttemptCause::Integrity(IntegrityError::IdleTimeout)),
        ),
    ]
    .into_iter()
    .enumerate()
    {
        let mut owned = OwnedChild::adopt(spawn_child(mode));
        let session = [150 + index as u8 * 2; 32];
        let challenge = [151 + index as u8 * 2; 32];
        let mut key = Zeroizing::new(vec![0; 32]);
        getrandom::fill(&mut key).unwrap();
        let launch_key = LaunchKey::from_owned(Zeroizing::new(key.to_vec())).unwrap();
        let attempt = ProcessProofAttempt::begin(
            &mut registry,
            &mut owned,
            session,
            challenge,
            launch_key,
            WAIT,
        )
        .unwrap();
        let outcome = attempt.exchange_owned_observation(key);
        assert!(outcome.child.is_ok());
        assert_eq!(outcome.reader, Some(ReaderStop::Joined));
        assert!(owned.poll_exit().unwrap().is_some());
        if let Some(cause) = expected {
            let failure = outcome.verdict.unwrap_err();
            assert_eq!(failure.cause, cause);
            assert_eq!(failure.cleanup_error, None);
            assert_eq!(outcome.observed_heartbeats, 1);
        } else {
            assert_eq!(outcome.verdict, Ok(()));
            assert_eq!(outcome.observed_heartbeats, 2);
        }
        assert_eq!(
            registry.verify_once(Instant::now(), session, &[0; 32]),
            Err(ProofError::Challenge(ChallengeError::UnknownOrConsumed))
        );
    }
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn bundled_worker_entrypoints_answer_native_diagnostic_proof() {
    use nova10_runtime::{
        bundled_worker::{observe_bundled_worker, BundledWorkerKind},
        pipe_observer::ReaderStop,
    };

    let python = PathBuf::from(env::var_os(PYTHON_ENV).expect("set absolute test Python path"));
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
        .canonicalize()
        .unwrap();
    let mut registry = ProofRegistry::new(Instant::now());
    for kind in [BundledWorkerKind::Goal, BundledWorkerKind::Plugin] {
        let outcome = observe_bundled_worker(&mut registry, &root, &python, kind, 5).unwrap();
        assert_eq!(outcome.verdict, Ok(()), "{kind:?}");
        assert!(outcome.child.is_ok());
        assert_eq!(outcome.reader, Some(ReaderStop::Joined));
        assert_eq!(outcome.observed_heartbeats, 5);
    }
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn caller_drives_bundled_pipe_session_and_cleanup() {
    use nova10_runtime::pipe_observer::ReaderStop;

    let python = PathBuf::from(env::var_os(PYTHON_ENV).expect("set absolute test Python path"));
    assert!(python.is_absolute() && python.is_file());
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
        .canonicalize()
        .unwrap();
    let mut registry = ProofRegistry::new(Instant::now());
    for entrypoint in ["goal_worker.py", "plugin_worker.py"] {
        for mode in ["complete", "incomplete", "budget", "drop"] {
            let mut command = Command::new(&python);
            command
                .args(["-E", "-s", "-S", "-B", "-u"])
                .arg(root.join(entrypoint))
                .arg("--native-proof-diagnostic")
                .current_dir(&root)
                .env_clear()
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .stderr(Stdio::null());
            #[cfg(windows)]
            if let Some(system_root) = env::var_os("SystemRoot") {
                command.env("SystemRoot", system_root);
            }
            let mut owned = OwnedChild::adopt(command.spawn().unwrap());
            let mut key = Zeroizing::new(vec![0; 32]);
            let mut session_id = [0; 32];
            let mut challenge = [0; 32];
            getrandom::fill(&mut key).unwrap();
            getrandom::fill(&mut session_id).unwrap();
            getrandom::fill(&mut challenge).unwrap();
            let launch_key = LaunchKey::from_owned(Zeroizing::new(key.to_vec())).unwrap();
            let attempt = ProcessProofAttempt::begin(
                &mut registry,
                &mut owned,
                session_id,
                challenge,
                launch_key,
                WAIT,
            )
            .unwrap();
            let mut session = attempt.open_challenged_session(key, 2).unwrap();
            assert_eq!(session.observed_heartbeats(), 0);
            assert_eq!(session.tick(), Ok(()));
            assert_eq!(session.pulse(), Ok(()));
            assert_eq!(session.observed_heartbeats(), 1);
            thread::sleep(Duration::from_millis(30));
            assert_eq!(session.tick(), Ok(()));
            if mode == "drop" {
                drop(session);
            } else {
                if mode != "incomplete" {
                    assert_eq!(session.pulse(), Ok(()));
                    assert_eq!(session.observed_heartbeats(), 2);
                }
                if mode == "budget" {
                    let failure = session.pulse().unwrap_err();
                    assert_eq!(failure.cause, AttemptCause::InvalidHeartbeatBudget);
                    assert_eq!(session.tick(), Err(failure));
                }
                let outcome = session.finish();
                assert!(outcome.child.is_ok());
                assert_eq!(outcome.reader, Some(ReaderStop::Joined));
                match mode {
                    "complete" => assert_eq!(outcome.verdict, Ok(())),
                    "incomplete" => {
                        assert_eq!(outcome.observed_heartbeats, 1);
                        assert_eq!(
                            outcome.verdict.unwrap_err().cause,
                            AttemptCause::IncompleteHeartbeatObservation
                        );
                    }
                    "budget" => assert_eq!(
                        outcome.verdict.unwrap_err().cause,
                        AttemptCause::InvalidHeartbeatBudget
                    ),
                    _ => unreachable!(),
                }
            }
            assert!(owned.poll_exit().unwrap().is_some());
        }
    }
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn fixed_bundled_launcher_drives_scoped_session() {
    use nova10_runtime::{
        bundled_worker::{drive_bundled_worker_session, BundledWorkerKind},
        pipe_observer::ReaderStop,
    };

    let python = PathBuf::from(env::var_os(PYTHON_ENV).expect("set absolute test Python path"));
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
        .canonicalize()
        .unwrap();
    let mut registry = ProofRegistry::new(Instant::now());
    for kind in [BundledWorkerKind::Goal, BundledWorkerKind::Plugin] {
        for (pulses, expected) in [
            (2, None),
            (1, Some(AttemptCause::IncompleteHeartbeatObservation)),
            (3, Some(AttemptCause::InvalidHeartbeatBudget)),
        ] {
            let outcome =
                drive_bundled_worker_session(&mut registry, &root, &python, kind, 2, |session| {
                    assert_eq!(session.observed_heartbeats(), 0);
                    assert_eq!(session.tick(), Ok(()));
                    for index in 0..pulses {
                        if index == 2 {
                            let failure = session.pulse().unwrap_err();
                            assert_eq!(failure.cause, AttemptCause::InvalidHeartbeatBudget);
                            assert_eq!(session.tick(), Err(failure));
                        } else {
                            assert_eq!(session.pulse(), Ok(()));
                            assert_eq!(session.observed_heartbeats(), index + 1);
                            thread::sleep(Duration::from_millis(30));
                            assert_eq!(session.tick(), Ok(()));
                        }
                    }
                })
                .unwrap();
            assert!(outcome.child.is_ok());
            assert_eq!(outcome.reader, Some(ReaderStop::Joined));
            assert_eq!(outcome.observed_heartbeats, pulses.min(2));
            match expected {
                None => assert_eq!(outcome.verdict, Ok(())),
                Some(cause) => assert_eq!(outcome.verdict.unwrap_err().cause, cause),
            }
        }
    }
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn fixed_owned_sessions_interleave_using_one_registry() {
    use nova10_runtime::{
        bundled_worker::{open_bundled_worker_session, BundledWorkerKind},
        pipe_observer::ReaderStop,
    };

    let python = PathBuf::from(env::var_os(PYTHON_ENV).expect("set absolute test Python path"));
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
        .canonicalize()
        .unwrap();
    let mut registry = ProofRegistry::new(Instant::now());
    let mut goal =
        open_bundled_worker_session(&mut registry, &root, &python, BundledWorkerKind::Goal, 2)
            .unwrap();
    assert_eq!(goal.pulse(), Ok(()));
    let mut plugin =
        open_bundled_worker_session(&mut registry, &root, &python, BundledWorkerKind::Plugin, 2)
            .unwrap();
    // The registry remains available while both child sessions are active.
    registry.tick(Instant::now()).unwrap();
    assert_eq!(goal.tick(), Ok(()));
    assert_eq!(plugin.pulse(), Ok(()));
    assert_eq!(goal.pulse(), Ok(()));
    let goal_outcome = goal.finish();
    assert_eq!(plugin.tick(), Ok(()));
    assert_eq!(plugin.pulse(), Ok(()));
    let plugin_outcome = plugin.finish();
    for outcome in [goal_outcome, plugin_outcome] {
        assert_eq!(outcome.verdict, Ok(()));
        assert_eq!(outcome.observed_heartbeats, 2);
        assert!(outcome.child.is_ok());
        assert_eq!(outcome.reader, Some(ReaderStop::Joined));
    }
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn incomplete_owned_session_does_not_stop_another_session() {
    use nova10_runtime::{
        bundled_worker::{open_bundled_worker_session, BundledWorkerKind},
        pipe_observer::ReaderStop,
    };

    let python = PathBuf::from(env::var_os(PYTHON_ENV).expect("set absolute test Python path"));
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
        .canonicalize()
        .unwrap();
    let mut registry = ProofRegistry::new(Instant::now());
    let mut goal =
        open_bundled_worker_session(&mut registry, &root, &python, BundledWorkerKind::Goal, 2)
            .unwrap();
    assert_eq!(goal.pulse(), Ok(()));
    let mut plugin =
        open_bundled_worker_session(&mut registry, &root, &python, BundledWorkerKind::Plugin, 2)
            .unwrap();
    let incomplete = goal.finish();
    assert_eq!(
        incomplete.verdict.unwrap_err().cause,
        AttemptCause::IncompleteHeartbeatObservation
    );
    assert!(incomplete.child.is_ok());
    assert_eq!(incomplete.reader, Some(ReaderStop::Joined));
    for _ in 0..2 {
        assert_eq!(plugin.pulse(), Ok(()));
    }
    let outcome = plugin.finish();
    assert_eq!(outcome.verdict, Ok(()));
    assert!(outcome.child.is_ok());
    assert_eq!(outcome.reader, Some(ReaderStop::Joined));
}

#[cfg(any(target_os = "linux", windows))]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn host_session_scope_rejects_duplicate_and_finishes_both_children() {
    use nova10_runtime::{
        bundled_worker::{
            preflight_bundled_workers, BundledWorkerError, BundledWorkerKind,
            BundledWorkerSessionError, BundledWorkerSessions,
        },
        pipe_observer::ReaderStop,
    };

    let python = PathBuf::from(env::var_os(PYTHON_ENV).expect("set absolute test Python path"));
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
        .canonicalize()
        .unwrap();
    let mut sessions = BundledWorkerSessions::default();
    let goal = BundledWorkerKind::Goal;
    let plugin = BundledWorkerKind::Plugin;
    sessions.open(&root, &python, goal, 2).unwrap();
    sessions.pulse(goal).unwrap();
    assert!(matches!(
        sessions.open(&root, &python, goal, 2),
        Err(BundledWorkerSessionError::Setup(
            BundledWorkerError::SessionAlreadyStarted
        ))
    ));
    sessions.open(&root, &python, plugin, 2).unwrap();
    sessions.tick(goal).unwrap();
    sessions.pulse(plugin).unwrap();
    sessions.pulse(plugin).unwrap();

    // Goal is incomplete; Plugin still receives independent cleanup evidence.
    let [goal_outcome, plugin_outcome] = sessions.finish_all();
    let goal_outcome = goal_outcome.unwrap();
    let plugin_outcome = plugin_outcome.unwrap();
    assert_eq!(
        goal_outcome.verdict.unwrap_err().cause,
        AttemptCause::IncompleteHeartbeatObservation
    );
    assert_eq!(plugin_outcome.verdict, Ok(()));
    assert_eq!(goal_outcome.observed_heartbeats, 1);
    assert_eq!(plugin_outcome.observed_heartbeats, 2);
    for outcome in [goal_outcome, plugin_outcome] {
        assert!(outcome.child.is_ok());
        assert_eq!(outcome.reader, Some(ReaderStop::Joined));
    }
    assert!(sessions
        .finish_all()
        .into_iter()
        .all(|outcome| outcome.is_none()));
    assert!(matches!(
        sessions.open(&root, &python, plugin, 2),
        Err(BundledWorkerSessionError::Setup(
            BundledWorkerError::SessionAlreadyStarted
        ))
    ));
    assert!(preflight_bundled_workers(&root, &python).is_ok());
}
