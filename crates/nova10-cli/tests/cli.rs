// Dosya Yolu: REPO_ROOT/crates/nova10-cli/tests/cli.rs
// Amac: CLI davranis testi
// Modul - Rust
// Version: 0.1.0
// Aciklama: CLI davranis testi
// Bagimli Oldugu Katman: Test

use std::{
    io::Write,
    process::{Command, Stdio},
};

const BIN: &str = env!("CARGO_BIN_EXE_nova10");

#[test]
fn version_matches_package() {
    let output = Command::new(BIN).arg("--version").output().unwrap();
    assert!(output.status.success());
    assert_eq!(
        String::from_utf8(output.stdout).unwrap().trim(),
        concat!("NOVA10 ", env!("CARGO_PKG_VERSION"))
    );
}

#[test]
fn unknown_and_extra_arguments_are_rejected() {
    for args in [vec!["execute"], vec!["--help", "extra"]] {
        let status = Command::new(BIN).args(args).output().unwrap().status;
        assert_eq!(status.code(), Some(2));
    }
}

#[test]
fn help_is_read_only_entrypoint() {
    let output = Command::new(BIN).arg("--help").output().unwrap();
    assert!(output.status.success());
    assert!(String::from_utf8(output.stdout)
        .unwrap()
        .contains("Usage: nova10"));
}

#[test]
fn fixture_chat_round_trips_turkish_through_canonical_cli() {
    let mut child = Command::new(BIN)
        .args(["chat", "--provider", "fixture"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all("Merhaba Türkiye\n".as_bytes())
        .unwrap();
    let output = child.wait_with_output().unwrap();
    assert!(output.status.success());
    assert_eq!(
        String::from_utf8(output.stdout).unwrap().trim(),
        "[FIXTURE - AI MODELİ DEĞİL] Girdi alındı: 16 UTF-8 bayt."
    );
}

fn frame(kind: u8, text: &str) -> Vec<u8> {
    let mut result = ((text.len() + 1) as u32).to_be_bytes().to_vec();
    result.push(kind);
    result.extend_from_slice(text.as_bytes());
    result
}

#[test]
fn presentation_stream_preserves_controls_and_terminates() {
    let mut child = Command::new(BIN)
        .args(["chat", "--interactive", "--framed", "--provider", "fixture"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let mut input = frame(1, "/reset");
    input.extend(frame(2, ""));
    input.extend(frame(3, ""));
    child.stdin.take().unwrap().write_all(&input).unwrap();
    let result = child.wait_with_output().unwrap();
    assert!(result.status.success());
    let mut expected = b"NOVA10-UI/1\n".to_vec();
    expected.extend(frame(5, concat!(env!("CARGO_PKG_VERSION"), "\nfixture")));
    expected.extend(frame(
        1,
        "[FIXTURE - AI MODELİ DEĞİL] Girdi alındı: 6 UTF-8 bayt.",
    ));
    expected.extend(frame(2, ""));
    expected.extend(frame(3, ""));
    assert_eq!(result.stdout, expected);
}

#[test]
fn presentation_stream_rejects_unknown_request_without_fallback() {
    let mut child = Command::new(BIN)
        .args(["chat", "--interactive", "--framed", "--provider", "fixture"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(&frame(99, ""))
        .unwrap();
    let result = child.wait_with_output().unwrap();
    assert_eq!(result.status.code(), Some(2));
    let mut expected = b"NOVA10-UI/1\n".to_vec();
    expected.extend(frame(5, concat!(env!("CARGO_PKG_VERSION"), "\nfixture")));
    expected.extend(frame(4, "INVALID_REQUEST"));
    assert_eq!(result.stdout, expected);
}
