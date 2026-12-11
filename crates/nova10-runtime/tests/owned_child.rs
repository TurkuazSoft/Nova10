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
fn qualify_linux_privileges(require_empty_bounding_set: bool) {
    use nova10_runtime::{
        identity::IdentityError,
        sandbox::{self, linux, SandboxBlocker},
    };
    use std::{fs, path::PathBuf};

    let tool = PathBuf::from(env::var_os("NOVA10_TEST_SETPRIV").expect("set trusted tool path"));
    assert!(tool.is_absolute() && tool.is_file());
    let executable = fs::canonicalize(env::current_exe().unwrap()).unwrap();
    let mut command = Command::new(tool);
    command.args(["--no-new-privs", "--inh-caps=-all", "--ambient-caps=-all"]);
    if require_empty_bounding_set {
        command.arg("--bounding-set=-all");
    }
    let child = command
        .arg("--")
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
    let privileges = linux::inspect_privilege_status(&mut child).unwrap();
    assert!(privileges.no_new_privileges);
    assert!(privileges.active_capabilities_empty());
    let seccomp = linux::inspect_seccomp_status(&mut child).unwrap();
    assert!(seccomp.no_new_privileges);
    // The host may already enforce seccomp. This is not a new policy proof.
    assert_eq!(
        seccomp.mode == linux::SeccompMode::Filter,
        seccomp.filter_count > 0
    );
    if require_empty_bounding_set {
        assert!(privileges.all_capability_sets_empty());
    }
    assert_eq!(
        sandbox::deny_unqualified_launch(),
        SandboxBlocker::AdapterUnqualified
    );
    assert!(child.terminate_and_reap().is_ok());
    assert_eq!(
        linux::inspect_no_new_privileges(&mut child),
        Err(linux::LinuxProbeError::Identity(IdentityError::ChildExited))
    );
    assert_eq!(
        linux::inspect_seccomp_status(&mut child),
        Err(linux::LinuxProbeError::Identity(IdentityError::ChildExited))
    );
}

#[cfg(target_os = "linux")]
#[test]
#[ignore = "requires trusted setpriv; mandatory Linux foundation CI"]
fn linux_no_new_privileges_is_observed_after_exec() {
    qualify_linux_privileges(false);
}

#[cfg(target_os = "linux")]
#[test]
#[ignore = "requires authorized bounding-set drop; separate native qualification"]
fn linux_empty_bounding_set_after_exec() {
    qualify_linux_privileges(true);
}

#[cfg(windows)]
const JOB_FIXTURE_FLAG: &str = "NOVA10_JOB_FIXTURE";

#[cfg(windows)]
#[test]
fn windows_job_fixture() {
    if env::var_os(JOB_FIXTURE_FLAG).is_some() {
        // Fixed trusted fixture, bounded even if containment fails.
        thread::sleep(Duration::from_secs(30));
    }
}

#[cfg(windows)]
#[test]
fn windows_job_candidate_enforces_process_limit_and_kill_on_close() {
    use nova10_runtime::sandbox::{self, SandboxBlocker};
    use win_custody::{Job, JobLimits, Launch, WaitOutcome};

    // @dev-id NOVA10-RUNTIME-027
    // @purpose Native job limitlerini kernel'den okuyup gercek child ile sinar.
    // @reason Sonradan job assignment containment boslugu olusturabilir.
    // @contract Trusted fixture only; no production worker launch or isolation claim.
    let limits = JobLimits::new().kill_on_close(true).active_processes(1);
    let job = Job::create(&limits).unwrap();
    let actual = job.limits().unwrap();
    assert!(actual.kills_on_close());
    assert_eq!(actual.active_process_limit(), Some(1));

    let executable = env::current_exe().unwrap();
    assert!(executable.is_absolute());
    let mut launch = Launch::new(executable);
    launch
        .args(["--exact", "windows_job_fixture"])
        .env_clear()
        .env(JOB_FIXTURE_FLAG, "1");
    if let Some(root) = env::var_os("SystemRoot") {
        launch.env("SystemRoot", root);
    }
    let child = launch.spawn_in_job(&job).unwrap();
    assert_eq!(
        child.wait(Some(Duration::ZERO)).unwrap(),
        WaitOutcome::TimedOut
    );
    assert!(launch.spawn_in_job(&job).is_err());
    assert_eq!(
        child.wait(Some(Duration::ZERO)).unwrap(),
        WaitOutcome::TimedOut
    );

    drop(job);
    assert_eq!(
        child.wait(Some(TEST_TIMEOUT)).unwrap(),
        WaitOutcome::Signaled
    );
    assert!(child.exit_code().unwrap().is_some());
    assert_eq!(
        sandbox::deny_unqualified_launch(),
        SandboxBlocker::AdapterUnqualified
    );
}

#[cfg(windows)]
#[test]
fn windows_job_candidate_explicit_termination() {
    use win_custody::{Job, JobLimits, Launch, WaitOutcome};

    const TERMINATION_CODE: u32 = 71;
    let limits = JobLimits::new().kill_on_close(true).active_processes(1);
    let job = Job::create(&limits).unwrap();
    let mut launch = Launch::new(env::current_exe().unwrap());
    launch
        .args(["--exact", "windows_job_fixture"])
        .env_clear()
        .env(JOB_FIXTURE_FLAG, "1");
    if let Some(root) = env::var_os("SystemRoot") {
        launch.env("SystemRoot", root);
    }
    let child = launch.spawn_in_job(&job).unwrap();
    assert_eq!(
        child.wait(Some(Duration::ZERO)).unwrap(),
        WaitOutcome::TimedOut
    );
    job.terminate(TERMINATION_CODE).unwrap();
    assert_eq!(
        child.wait(Some(TEST_TIMEOUT)).unwrap(),
        WaitOutcome::Signaled
    );
    assert_eq!(child.exit_code().unwrap(), Some(TERMINATION_CODE));
}

#[cfg(windows)]
const DESCENDANT_FIXTURE_FLAG: &str = "NOVA10_JOB_DESCENDANT_FIXTURE";

#[cfg(windows)]
#[test]
fn windows_job_leaf_fixture() {}

#[cfg(windows)]
#[test]
fn windows_job_descendant_fixture() {
    let Ok(mode) = env::var(DESCENDANT_FIXTURE_FLAG) else {
        return;
    };
    assert!(matches!(mode.as_str(), "allow" | "deny"));
    let mut command = Command::new(env::current_exe().unwrap());
    command
        .args(["--exact", "windows_job_leaf_fixture"])
        .env_clear()
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    if let Some(root) = env::var_os("SystemRoot") {
        command.env("SystemRoot", root);
    }
    match command.spawn() {
        Ok(child) => {
            let mut child = OwnedChild::adopt(child);
            let start = Instant::now();
            let status = loop {
                if let Some(status) = child.poll_exit().unwrap() {
                    break status;
                }
                assert!(start.elapsed() < TEST_TIMEOUT, "leaf did not exit");
                thread::sleep(Duration::from_millis(10));
            };
            assert_eq!(mode, "allow", "descendant unexpectedly created");
            assert!(status.success());
        }
        Err(_) => assert_eq!(mode, "deny", "positive descendant control failed"),
    }
}

// @dev-id NOVA10-RUNTIME-030
// @purpose Job icindeki child surecinin yeni child olusturmasini sinar.
// @reason Host tarafindan ikinci launch reddi descendant davranisini kanitlamaz.
// @contract Fixed leaf, positive control, bounded waits; no production admission.
#[cfg(windows)]
#[test]
fn windows_job_candidate_limits_actual_descendant_creation() {
    use win_custody::{Job, JobLimits, Launch, WaitOutcome};

    for (limit, mode) in [(2, "allow"), (1, "deny")] {
        let limits = JobLimits::new().kill_on_close(true).active_processes(limit);
        let job = Job::create(&limits).unwrap();
        assert_eq!(job.limits().unwrap().active_process_limit(), Some(limit));
        let mut launch = Launch::new(env::current_exe().unwrap());
        launch
            .args(["--exact", "windows_job_descendant_fixture"])
            .env_clear()
            .env(DESCENDANT_FIXTURE_FLAG, mode);
        if let Some(root) = env::var_os("SystemRoot") {
            launch.env("SystemRoot", root);
        }
        let child = launch.spawn_in_job(&job).unwrap();
        assert_eq!(
            child.wait(Some(TEST_TIMEOUT)).unwrap(),
            WaitOutcome::Signaled
        );
        assert_eq!(child.exit_code().unwrap(), Some(0));
    }
}

#[cfg(windows)]
const TREE_PORT_FLAG: &str = "NOVA10_JOB_TREE_PORT";
#[cfg(windows)]
const TREE_READY_BYTE: u8 = 0x51;

#[cfg(windows)]
#[test]
fn windows_job_tree_leaf_fixture() {
    use std::{io::Write, net::TcpStream};

    let Ok(port) = env::var(TREE_PORT_FLAG) else {
        return;
    };
    let port: u16 = port.parse().unwrap();
    let mut stream =
        TcpStream::connect_timeout(&([127, 0, 0, 1], port).into(), TEST_TIMEOUT).unwrap();
    stream.set_write_timeout(Some(TEST_TIMEOUT)).unwrap();
    stream.write_all(&[TREE_READY_BYTE]).unwrap();
    // A finite lifetime even if job termination fails.
    thread::sleep(Duration::from_secs(30));
}

#[cfg(windows)]
#[test]
fn windows_job_tree_root_fixture() {
    let Ok(port) = env::var(TREE_PORT_FLAG) else {
        return;
    };
    let mut command = Command::new(env::current_exe().unwrap());
    command
        .args(["--exact", "windows_job_tree_leaf_fixture"])
        .env_clear()
        .env(TREE_PORT_FLAG, port)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    if let Some(root) = env::var_os("SystemRoot") {
        command.env("SystemRoot", root);
    }
    let mut child = OwnedChild::adopt(command.spawn().unwrap());
    let start = Instant::now();
    while start.elapsed() < Duration::from_secs(30) {
        assert!(child.poll_exit().unwrap().is_none(), "leaf exited early");
        thread::sleep(Duration::from_millis(10));
    }
    child.terminate_and_reap().unwrap();
}

// @dev-id NOVA10-RUNTIME-031
// @purpose Native job sonlandirmasinda root ve leaf baglantisini gozlemler.
// @reason Root handle tek basina alt surecin temizligini kanitlamaz.
// @contract Fixed loopback fixture; EOF is transport evidence, not leaf handle attestation.
#[cfg(windows)]
#[test]
fn windows_job_termination_closes_live_descendant_connection() {
    use std::net::TcpListener;
    use win_custody::{Job, JobLimits, Launch, WaitOutcome};

    const TERMINATION_CODE: u32 = 72;
    let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
    listener.set_nonblocking(true).unwrap();
    let port = listener.local_addr().unwrap().port();
    let limits = JobLimits::new().kill_on_close(true).active_processes(2);
    let job = Job::create(&limits).unwrap();
    let mut launch = Launch::new(env::current_exe().unwrap());
    launch
        .args(["--exact", "windows_job_tree_root_fixture"])
        .env_clear()
        .env(TREE_PORT_FLAG, port.to_string());
    if let Some(root) = env::var_os("SystemRoot") {
        launch.env("SystemRoot", root);
    }
    let root = launch.spawn_in_job(&job).unwrap();
    let start = Instant::now();
    let mut stream = loop {
        assert!(start.elapsed() < TEST_TIMEOUT, "leaf connection timed out");
        match listener.accept() {
            Ok((stream, _)) => break stream,
            Err(error) if error.kind() == io::ErrorKind::WouldBlock => {
                thread::sleep(Duration::from_millis(10));
            }
            Err(error) => panic!("fixture accept failed: {}", error.kind()),
        }
    };
    stream.set_nonblocking(false).unwrap();
    stream.set_read_timeout(Some(TEST_TIMEOUT)).unwrap();
    let mut ready = [0];
    stream.read_exact(&mut ready).unwrap();
    assert_eq!(ready, [TREE_READY_BYTE]);
    assert_eq!(
        root.wait(Some(Duration::ZERO)).unwrap(),
        WaitOutcome::TimedOut
    );
    stream
        .set_read_timeout(Some(Duration::from_millis(100)))
        .unwrap();
    let error = stream.read(&mut ready).unwrap_err();
    assert!(matches!(
        error.kind(),
        io::ErrorKind::TimedOut | io::ErrorKind::WouldBlock
    ));
    job.terminate(TERMINATION_CODE).unwrap();
    assert_eq!(
        root.wait(Some(TEST_TIMEOUT)).unwrap(),
        WaitOutcome::Signaled
    );
    assert_eq!(root.exit_code().unwrap(), Some(TERMINATION_CODE));
    stream.set_read_timeout(Some(TEST_TIMEOUT)).unwrap();
    match stream.read(&mut ready) {
        Ok(0) => {}
        Err(error) if error.kind() == io::ErrorKind::ConnectionReset => {}
        other => panic!("leaf connection remained open: {other:?}"),
    }
}

// @dev-id NOVA10-RUNTIME-032
// @purpose AppContainer icindeki gercek Rust surecinden sentetik dosya erisimini sinar.
// @reason Host thread token testi tek basina calisan worker erisimini kanitlamaz.
// @contract Fixed synthetic files and loopback only; no user paths or writes.
#[cfg(windows)]
#[test]
fn windows_appcontainer_file_fixture() {
    use std::{
        fs::{self, OpenOptions},
        net::TcpStream,
    };

    if env::var_os("NOVA10_APPCONTAINER_FILE_FIXTURE").is_none() {
        return;
    }
    assert_eq!(env::var("NOVA10_APPCONTAINER_FILE_FIXTURE").unwrap(), "1");
    const SENTINEL: &[u8] = b"nova10-synthetic-file";
    const ERROR_ACCESS_DENIED: i32 = 5;
    use nova10_runtime::sandbox::windows::{classify_loopback_error, LoopbackObservation};

    const LIVE_ACCESS_SUCCESS_CODE: i32 = 76;
    const LIVE_ACCESS_TIMEOUT_CODE: i32 = 77;
    assert_eq!(fs::read("allowed.txt").unwrap(), SENTINEL);
    let denied = fs::read("denied.txt").unwrap_err();
    assert_eq!(denied.raw_os_error(), Some(ERROR_ACCESS_DENIED));
    let write = OpenOptions::new()
        .write(true)
        .open("allowed.txt")
        .unwrap_err();
    assert_eq!(write.raw_os_error(), Some(ERROR_ACCESS_DENIED));

    let port: u16 = env::var("NOVA10_APPCONTAINER_LOOPBACK_PORT")
        .unwrap()
        .parse()
        .unwrap();
    assert_ne!(port, 0);
    let address = ([127, 0, 0, 1], port).into();
    let denied = TcpStream::connect_timeout(&address, Duration::from_secs(2)).unwrap_err();
    let code = match classify_loopback_error(&denied) {
        Some(LoopbackObservation::AccessDenied) => LIVE_ACCESS_SUCCESS_CODE,
        Some(LoopbackObservation::TimedOut) => LIVE_ACCESS_TIMEOUT_CODE,
        None => panic!("unexpected loopback error: {denied:?}"),
    };
    // Distinct completion markers; a zero-test run cannot satisfy either.
    std::process::exit(code);
}
