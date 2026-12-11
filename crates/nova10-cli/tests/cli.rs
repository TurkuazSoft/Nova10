// Dosya Yolu: REPO_ROOT/crates/nova10-cli/tests/cli.rs
// Amac: CLI davranis testi
// Modul - Rust
// Version: 0.1.0
// Aciklama: CLI davranis testi
// Bagimli Oldugu Katman: Test

use std::process::Command;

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
