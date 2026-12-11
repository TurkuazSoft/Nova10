// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/process_identity.rs
// Amac: Gercek child process snapshot testleri
// Modul - Rust
// Version: 0.1.0
// Aciklama: Linux ve opt-in Windows instance kontrolu
// Bagimli Oldugu Katman: Runtime | OS | Test

#[cfg(any(target_os = "linux", all(windows, feature = "experimental-auth")))]
use nova10_runtime::identity::verify;
use nova10_runtime::{
    child::OwnedChild,
    identity::{capture, IdentityError},
};
use std::{
    env,
    io::{self, Read},
    process::{Child, Command, Stdio},
};

const FIXTURE: &str = "NOVA10_IDENTITY_FIXTURE";

#[test]
fn identity_fixture() {
    if env::var_os(FIXTURE).is_some() {
        let mut byte = [0_u8; 1];
        assert_eq!(io::stdin().read(&mut byte).unwrap(), 0);
    }
}

fn spawn_child() -> Child {
    Command::new(env::current_exe().unwrap())
        .args(["--exact", "identity_fixture", "--nocapture"])
        .env_clear()
        .env(FIXTURE, "1")
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .unwrap()
}

fn spawn() -> OwnedChild {
    OwnedChild::adopt(spawn_child())
}

#[cfg(any(target_os = "linux", all(windows, feature = "experimental-auth")))]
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

#[cfg(not(any(target_os = "linux", all(windows, feature = "experimental-auth"))))]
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

#[cfg(windows)]
#[test]
fn windows_candidate_queries_original_child_creation_time() {
    use win_custody::Process;

    let first = spawn_child();
    let second = spawn_child();
    let first_pid = first.id();
    let second_pid = second.id();
    let first = OwnedChildWithQuery::new(first);
    let second = OwnedChildWithQuery::new(second);
    let first_identity = first.identity();
    let second_identity = second.identity();
    assert_eq!(first_identity.0, first_pid);
    assert_eq!(second_identity.0, second_pid);
    assert_ne!(first_identity, second_identity);
    assert_ne!(first_identity.1, 0);
    assert_ne!(second_identity.1, 0);
    assert_eq!(first.identity(), first_identity);

    let OwnedChildWithQuery { mut owned, query } = first;
    assert_eq!(owned.poll_exit().unwrap(), None);
    owned.terminate_and_reap().unwrap();
    drop(owned);
    // The original OS object is still available through its retained duplicate.
    assert_eq!(query.pid().unwrap(), first_identity.0);
    assert_eq!(query.creation_time().unwrap(), first_identity.1);

    let mut other = second.owned;
    other.terminate_and_reap().unwrap();

    struct OwnedChildWithQuery {
        owned: OwnedChild,
        query: Process,
    }

    impl OwnedChildWithQuery {
        fn new(child: Child) -> Self {
            let query = Process::from_child(&child).unwrap();
            Self {
                owned: OwnedChild::adopt(child),
                query,
            }
        }

        fn identity(&self) -> (u32, u64) {
            (
                self.query.pid().unwrap(),
                self.query.creation_time().unwrap(),
            )
        }
    }
}

#[cfg(all(windows, feature = "experimental-auth"))]
#[test]
fn windows_snapshot_context_matches_native_creation_time() {
    let child = spawn_child();
    let pid = child.id();
    let query = win_custody::Process::from_child(&child).unwrap();
    let creation_time = query.creation_time().unwrap();
    let mut owned = OwnedChild::adopt(child);
    let snapshot = capture(&mut owned).unwrap();
    let mut expected = [0; 17];
    expected[0] = 2;
    expected[1..5].copy_from_slice(&pid.to_be_bytes());
    expected[9..].copy_from_slice(&creation_time.to_be_bytes());
    assert_eq!(snapshot.diagnostic_context(), expected);
    assert_eq!(verify(&mut owned, &snapshot), Ok(()));
    owned.terminate_and_reap().unwrap();
    assert_eq!(capture(&mut owned), Err(IdentityError::ChildExited));
}
