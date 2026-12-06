// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/python_proof.rs
// Amac: Gercek Rust/Python proof uyumluluk testi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Private pipe fixture, bounded wait ve tek kullanimli MAC verdict
// Bagimli Oldugu Katman: Runtime | IPC | Test

#![cfg(feature = "experimental-auth")]

use nova10_ipc::{
    auth_proof::{LaunchKey, ProofError, ProofRegistry},
    auth_transcript::HelloTranscript,
    challenge::ChallengeError,
    decode_frame,
    stream::{FrameReader, StreamError},
};
use nova10_runtime::{
    child::OwnedChild,
    identity::{self, IdentityError},
};
use std::{
    env,
    io::Write,
    path::PathBuf,
    process::{ChildStdin, Command, Stdio},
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

impl LiveFixture {
    fn spawn(mode: &str) -> Self {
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
        let mut child = command.spawn().unwrap();
        let input = child.stdin.take().unwrap();
        let output = child.stdout.take().unwrap();
        let owned = OwnedChild::adopt(child);
        let (sender, receiver) = mpsc::sync_channel(1);
        let reader = thread::spawn(move || {
            let mut reader = FrameReader::new(output);
            let _ = sender.send(reader.read_frame());
        });
        Self {
            owned,
            input,
            receiver,
            reader,
        }
    }

    fn exchange(
        &mut self,
        session: [u8; 32],
        challenge: [u8; 32],
        binding: [u8; 32],
    ) -> Vec<u8> {
        let packet = Zeroizing::new([KEY, session, challenge, binding].concat());
        self.input.write_all(&packet).unwrap();
        drop(packet);
        let frame = self.receiver.recv_timeout(WAIT).unwrap().unwrap().unwrap();
        let body = decode_frame(&frame).unwrap();
        assert!(body.is_ascii() && body.len() <= 64 && body.len() % 2 == 0);
        body.as_bytes()
            .chunks_exact(2)
            .map(|pair| u8::from_str_radix(std::str::from_utf8(pair).unwrap(), 16).unwrap())
            .collect()
    }

    fn finish(mut self) {
        drop(self.input);
        self.owned.terminate_and_reap().unwrap();
        self.reader.join().unwrap();
    }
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

#[cfg(target_os = "linux")]
#[test]
#[ignore = "requires trusted Python; mandatory feature CI"]
fn linux_live_snapshot_is_bound_to_proof_context() {
    use sha2::{Digest, Sha256};

    let mut fixture = LiveFixture::spawn("valid");
    let mut other = LiveFixture::spawn("valid");
    let snapshot = identity::capture(&mut fixture.owned).unwrap();
    let other_snapshot = identity::capture(&mut other.owned).unwrap();
    let session = [20; 32];
    let challenge = [21; 32];
    let digest = |context: [u8; 16]| -> [u8; 32] {
        let mut hasher = Sha256::new();
        hasher.update(b"NOVA10/DIAGNOSTIC-PROCESS/1\0");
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
    for (registry, context) in [(&mut registry, binding), (&mut mismatched, other_binding)] {
        let transcript = HelloTranscript::new(session, challenge, context).unwrap();
        let key = LaunchKey::from_owned(Zeroizing::new(KEY.to_vec())).unwrap();
        registry.issue(now, transcript, key, WAIT).unwrap();
    }
    let proof = fixture.exchange(session, challenge, binding);
    identity::verify(&mut fixture.owned, &snapshot).unwrap();
    assert_eq!(
        mismatched.verify_once(Instant::now(), session, &proof),
        Err(ProofError::InvalidProof)
    );
    assert_eq!(
        registry.verify_once(Instant::now(), session, &proof),
        Ok(())
    );
    identity::verify(&mut fixture.owned, &snapshot).unwrap();

    fixture.owned.terminate_and_reap().unwrap();
    assert_eq!(
        identity::verify(&mut fixture.owned, &snapshot),
        Err(IdentityError::ChildExited)
    );
    fixture.finish();
    other.finish();
}

#[cfg(not(target_os = "linux"))]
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
