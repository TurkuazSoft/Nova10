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
    stream::FrameReader,
};
use nova10_runtime::child::OwnedChild;
use std::{
    env,
    io::Write,
    path::PathBuf,
    process::{Command, Stdio},
    sync::mpsc,
    thread,
    time::{Duration, Instant},
};
use zeroize::Zeroizing;

const WAIT: Duration = Duration::from_secs(10);
const PYTHON_ENV: &str = "NOVA10_TEST_PYTHON";
// Public synthetic data, not production credentials.
const KEY: [u8; 32] = [7; 32];
const BINDING: [u8; 32] = [3; 32];

fn python_proof(mode: &str, session: [u8; 32], challenge: [u8; 32]) -> Vec<u8> {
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
    let mut input = child.stdin.take().unwrap();
    let output = child.stdout.take().unwrap();
    let mut owned = OwnedChild::adopt(child);
    let (sender, receiver) = mpsc::sync_channel(1);
    let reader = thread::spawn(move || {
        let mut reader = FrameReader::new(output);
        let _ = sender.send(reader.read_frame());
    });
    let packet = Zeroizing::new([KEY, session, challenge, BINDING].concat());
    input.write_all(&packet).unwrap();
    drop(input);
    drop(packet);
    let result = receiver.recv_timeout(WAIT);
    // Always attempt direct-child cleanup before interpreting the response.
    owned.terminate_and_reap().unwrap();
    reader.join().unwrap();
    let frame = result.unwrap().unwrap().unwrap();
    let body = decode_frame(&frame).unwrap();
    assert!(body.is_ascii() && body.len() <= 64 && body.len() % 2 == 0);
    body.as_bytes()
        .chunks_exact(2)
        .map(|pair| u8::from_str_radix(std::str::from_utf8(pair).unwrap(), 16).unwrap())
        .collect()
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
