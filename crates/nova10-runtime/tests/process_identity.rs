// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/process_identity.rs
// Amac: Gercek child process snapshot testleri
// Modul - Rust
// Version: 0.1.0
// Aciklama: Linux instance kontrolu ve unsupported platform reddi
// Bagimli Oldugu Katman: Runtime | OS | Test

#[cfg(target_os = "linux")]
use nova10_runtime::identity::verify;
use nova10_runtime::{
    child::OwnedChild,
    identity::{capture, IdentityError},
};
use std::{
    env,
    io::{self, Read},
    process::{Command, Stdio},
};

const FIXTURE: &str = "NOVA10_IDENTITY_FIXTURE";

#[test]
fn identity_fixture() {
    if env::var_os(FIXTURE).is_some() {
        let mut byte = [0_u8; 1];
        assert_eq!(io::stdin().read(&mut byte).unwrap(), 0);
    }
}

fn spawn() -> OwnedChild {
    let child = Command::new(env::current_exe().unwrap())
        .args(["--exact", "identity_fixture", "--nocapture"])
        .env_clear()
        .env(FIXTURE, "1")
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .unwrap();
    OwnedChild::adopt(child)
}

#[cfg(target_os = "linux")]
#[test]
fn live_instance_matches_only_its_own_snapshot() {
    let mut first = spawn();
    let mut second = spawn();
    let identity = capture(&mut first).unwrap();
    assert_eq!(verify(&mut first, &identity), Ok(()));
    assert_eq!(
        verify(&mut second, &identity),
        Err(IdentityError::IdentityMismatch)
    );
    first.terminate_and_reap().unwrap();
    assert_eq!(
        verify(&mut first, &identity),
        Err(IdentityError::ChildExited)
    );
    second.terminate_and_reap().unwrap();
}

#[cfg(not(target_os = "linux"))]
#[test]
fn unsupported_platform_cannot_capture_identity() {
    let mut child = spawn();
    assert_eq!(capture(&mut child), Err(IdentityError::UnsupportedPlatform));
    child.terminate_and_reap().unwrap();
}

#[cfg(windows)]
#[test]
fn windows_owned_handle_can_be_duplicated_without_pid_lookup() {
    use std::os::windows::io::AsHandle;

    let mut child = spawn();
    assert_eq!(child.poll_exit().unwrap(), None);
    let first = child.borrow_process_handle().try_clone_to_owned().unwrap();
    drop(first);
    assert_eq!(child.poll_exit().unwrap(), None);

    let retained = child.borrow_process_handle().try_clone_to_owned().unwrap();
    let status = child.terminate_and_reap().unwrap();
    assert_eq!(child.poll_exit().unwrap(), Some(status));
    drop(child);

    // A duplicate is independently owned even after the original is dropped.
    let duplicate = retained.as_handle().try_clone_to_owned().unwrap();
    drop(duplicate);
    drop(retained);
}
