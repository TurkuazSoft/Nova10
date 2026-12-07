// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/owned_child.rs
// Amac: Gercek Windows ve Linux child lifecycle testleri
// Modul - Rust
// Version: 0.1.0
// Aciklama: Sabit test executable ile exit ve cleanup dogrulamasi
// Bagimli Oldugu Katman: Runtime | OS

use nova10_runtime::child::OwnedChild;
use std::{
    env,
    io::{self, Read},
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant},
};

const FIXTURE_FLAG: &str = "NOVA10_OWNED_CHILD_FIXTURE";
const TEST_TIMEOUT: Duration = Duration::from_secs(10);

// The normal test run returns immediately. Only the test-only subprocess
// is instructed to read its private stdin until EOF.
#[test]
fn child_fixture() {
    if env::var_os(FIXTURE_FLAG).is_some() {
        let mut byte = [0_u8; 1];
        assert_eq!(io::stdin().read(&mut byte).unwrap(), 0);
    }
}

fn spawn_fixture(stdin: Stdio) -> OwnedChild {
    let child = Command::new(env::current_exe().unwrap())
        .args(["--exact", "child_fixture", "--nocapture"])
        .env_clear()
        .env(FIXTURE_FLAG, "1")
        .stdin(stdin)
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .unwrap();
    OwnedChild::adopt(child)
}

#[test]
fn natural_exit_is_reaped_and_cached() {
    let mut child = spawn_fixture(Stdio::null());
    assert_ne!(child.diagnostic_pid(), 0);
    let start = Instant::now();
    let status = loop {
        if let Some(status) = child.poll_exit().unwrap() {
            break status;
        }
        assert!(start.elapsed() < TEST_TIMEOUT, "fixture did not exit");
        thread::sleep(Duration::from_millis(10));
    };
    assert!(status.success());
    assert_eq!(child.poll_exit().unwrap(), Some(status));
    assert_eq!(child.terminate_and_reap().unwrap(), status);
}

#[test]
fn owned_live_child_can_be_terminated_and_reaped() {
    let mut child = spawn_fixture(Stdio::piped());
    assert_eq!(child.poll_exit().unwrap(), None);
    let status = child.terminate_and_reap().unwrap();
    assert!(!status.success());
    assert_eq!(child.poll_exit().unwrap(), Some(status));
    assert_eq!(child.terminate_and_reap().unwrap(), status);
}

#[cfg(target_os = "linux")]
#[test]
#[ignore = "requires trusted setpriv; mandatory Linux qualification CI"]
fn linux_no_new_privileges_is_observed_after_exec() {
    use nova10_runtime::{
        identity::IdentityError,
        sandbox::{self, linux, SandboxBlocker},
    };
    use std::{fs, path::PathBuf};

    let tool = PathBuf::from(env::var_os("NOVA10_TEST_SETPRIV").expect("set trusted tool path"));
    assert!(tool.is_absolute() && tool.is_file());
    let executable = fs::canonicalize(env::current_exe().unwrap()).unwrap();
    let child = Command::new(tool)
        .args(["--no-new-privs", "--"])
        .arg(&executable)
        .args(["--exact", "child_fixture", "--nocapture"])
        .env_clear()
        .env(FIXTURE_FLAG, "1")
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .unwrap();
    let mut child = OwnedChild::adopt(child);
    let proc_exe = format!("/proc/{}/exe", child.diagnostic_pid());
    let start = Instant::now();
    // Wait for the fixed fixture executable, not just the setpriv wrapper.
    loop {
        assert!(child.poll_exit().unwrap().is_none(), "fixture exited early");
        if fs::read_link(&proc_exe).is_ok_and(|path| path == executable) {
            break;
        }
        assert!(start.elapsed() < TEST_TIMEOUT, "fixture exec not observed");
        thread::sleep(Duration::from_millis(10));
    }
    assert_eq!(linux::inspect_no_new_privileges(&mut child), Ok(true));
    assert_eq!(
        sandbox::deny_unqualified_launch(),
        SandboxBlocker::AdapterUnqualified
    );
    assert!(child.terminate_and_reap().is_ok());
    assert_eq!(
        linux::inspect_no_new_privileges(&mut child),
        Err(linux::LinuxProbeError::Identity(IdentityError::ChildExited))
    );
}
