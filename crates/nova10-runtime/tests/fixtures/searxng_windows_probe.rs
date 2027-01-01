// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/fixtures/searxng_windows_probe.rs
// Amac: Exact CPython Windows Proactor ve izolasyon on kosul kaniti.
// Modul - Rust Test | BURAK DEV STANDARD
//! Explicit QA only. Reuse the fixed PDF custody helpers; no product route.
use super::*;
use std::process::{Command, Stdio};

const LIMIT: u64 = 4096;
const INVENTORY_SHA: &str = "3d378697f44f27db7cce81c6efa39ef7f3a4dbd0117269f774e7ff6cbc4ee692";
const GUEST: &[u8] = include_bytes!("../../../../tools/searxng-qa/windows_eventloop_guest.py");

fn no_loopback_exemption(sid: &str) {
    let python = PathBuf::from(required("NOVA10_SEARX_HOST_PYTHON"));
    let helper = PathBuf::from(required("NOVA10_SEARX_EXEMPTION_HELPER"));
    assert!(python.is_absolute() && helper.is_absolute());
    assert_eq!(
        read(&helper, 16 * 1024),
        include_bytes!("../../../../tools/verify_searxng_windows_exemption.py")
    );
    let mut child = Command::new(python)
        .arg("-I")
        .arg("-B")
        .arg(helper)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("SEARX_NATIVE_EXEMPTION_HOST");
    child
        .stdin
        .take()
        .unwrap()
        .write_all(sid.as_bytes())
        .unwrap();
    let output = child.wait_with_output().unwrap();
    assert!(output.status.success() && output.stderr.is_empty());
    assert_eq!(
        std::str::from_utf8(&output.stdout).unwrap().trim(),
        "WINDOWS_APPCONTAINER_NO_LOOPBACK_EXEMPTION"
    );
    println!("SEARX_NATIVE_NO_LOOPBACK_EXEMPTION");
}

fn positive_control(listener: &TcpListener) {
    listener.set_nonblocking(false).unwrap();
    let addr = listener.local_addr().unwrap();
    let mut tcp = TcpStream::connect_timeout(&addr, Duration::from_secs(2)).unwrap();
    let (mut positive, _) = listener.accept().unwrap();
    positive
        .set_read_timeout(Some(Duration::from_secs(2)))
        .unwrap();
    tcp.write_all(b"OK").unwrap();
    let mut marker = [0; 2];
    positive.read_exact(&mut marker).unwrap();
    assert_eq!(&marker, b"OK");
    drop(tcp);
    drop(positive);
    listener.set_nonblocking(true).unwrap();
}

#[test]
#[ignore = "only explicit fixed synthetic SearXNG Windows preflight"]
fn fixed_searxng_windows_eventloop() {
    assert_eq!(required("NOVA10_SEARX_QA"), "fixed-eventloop-only");
    let parent = PathBuf::from(required("NOVA10_SEARX_QA_ROOT"));
    assert!(parent.is_absolute());
    let root = parent.join("runtime");
    let before = inventory(&root);
    let expected_bytes = read(&parent.join("inventory.tsv"), 32 * 1024);
    assert_eq!(digest(&expected_bytes), INVENTORY_SHA);
    assert_eq!(required("NOVA10_SEARX_INVENTORY_SHA"), INVENTORY_SHA);
    assert_eq!(before.len(), 39);
    let expected: BTreeMap<_, _> = std::str::from_utf8(&expected_bytes)
        .unwrap()
        .lines()
        .map(|line| {
            let (hash, name) = line.split_once('\t').unwrap();
            (name.to_owned(), hash.to_owned())
        })
        .collect();
    assert_eq!(before, expected);
    assert_eq!(read(&root.join("windows_eventloop_guest.py"), 16384), GUEST);
    assert_eq!(
        read(&root.join("python314._pth"), 1024),
        b"python314.zip\n.\n"
    );
    assert_eq!(
        read(&root.join("outside.txt"), 1024),
        b"synthetic host sentinel"
    );
    assert!(!root.join("never-created.txt").exists());

    let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).unwrap();
    let addr = listener.local_addr().unwrap();
    positive_control(&listener);

    let mut random = [0_u8; 16];
    getrandom::fill(&mut random).unwrap();
    let name = format!("Nova10.SearxQA.{:032x}", u128::from_be_bytes(random));
    let profile = AppContainerProfile::create_or_open(&name, &name, &name).unwrap();
    assert!(profile.was_created());
    let mut guard = Profile(Some(profile));
    let profile = guard.0.as_ref().unwrap();
    let sid = profile.sid_string().unwrap();
    let owner = current_user_sid_string().unwrap();
    assert!(sid.starts_with("S-1-15-2-") && owner.starts_with("S-1-"));
    no_loopback_exemption(&sid);
    SecurityDescriptor::from_sddl(&format!("D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{owner})"))
        .unwrap()
        .apply_to_tree(&parent, true)
        .unwrap();
    SecurityDescriptor::from_sddl(&format!(
        "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{owner})(A;OICI;GRGX;;;{sid})"
    ))
    .unwrap()
    .apply_to_tree(&root, true)
    .unwrap();
    SecurityDescriptor::from_sddl(&format!("D:P(A;;FA;;;SY)(A;;FA;;;{owner})"))
        .unwrap()
        .apply_to_tree(&root.join("outside.txt"), true)
        .unwrap();
    assert_eq!(inventory(&root), before);

    let output_path = parent.join("stdout");
    let error_path = parent.join("stderr");
    let output = File::create_new(&output_path).unwrap();
    let error = File::create_new(&error_path).unwrap();
    let input = File::open(parent.join("input")).unwrap();
    let limits = JobLimits::new()
        .kill_on_close(true)
        .active_processes(1)
        .process_memory(256 * 1024 * 1024);
    let job = Job::create(&limits).unwrap();
    assert_eq!(job.limits().unwrap(), limits);
    let exe = root.join("python.exe");
    let mut launch = Launch::new(&exe);
    launch
        .arg("-I")
        .arg("-B")
        .arg("windows_eventloop_guest.py")
        .arg(addr.port().to_string())
        .app_container(profile)
        .current_dir(&root)
        .env_clear()
        .env("SystemRoot", required("SystemRoot"))
        .env("LOCALAPPDATA", required("LOCALAPPDATA"))
        .stdin(&input)
        .stdout(&output)
        .stderr(&error);
    let suspended = launch.spawn_suspended_in_job(&job).unwrap();
    assert_eq!(
        suspended.process().wait(Some(Duration::ZERO)).unwrap(),
        WaitOutcome::TimedOut
    );
    assert!(suspended.process().is_app_container().unwrap());
    for capability in [
        "internetClient",
        "internetClientServer",
        "privateNetworkClientServer",
    ] {
        assert!(!suspended.process().has_capability(capability).unwrap());
    }
    assert_eq!(
        fs::canonicalize(suspended.process().image_path().unwrap()).unwrap(),
        fs::canonicalize(&exe).unwrap()
    );
    assert!(launch.spawn_suspended_in_job(&job).is_err());
    assert_eq!(job.limits().unwrap(), limits);
    let process = suspended.resume().unwrap();
    let deadline = Instant::now() + Duration::from_secs(25);
    loop {
        let oversize = [&output_path, &error_path]
            .iter()
            .any(|p| fs::metadata(p).unwrap().len() > LIMIT);
        if oversize || Instant::now() >= deadline {
            job.terminate(78).unwrap();
            assert_eq!(
                process.wait(Some(Duration::from_secs(5))).unwrap(),
                WaitOutcome::Signaled
            );
            let entered = !oversize
                && read(&output_path, LIMIT).starts_with(b"SEARX_NATIVE_CONTROLS_OBSERVED ");
            println!("SEARX_NATIVE_DEADLINE controls_passed={entered} oversize={oversize}");
            panic!("fixed SearXNG eventloop preflight exceeded cap or deadline");
        }
        if process.wait(Some(Duration::from_millis(20))).unwrap() == WaitOutcome::Signaled {
            break;
        }
    }
    let exit = process.exit_code().unwrap();
    println!("SEARX_NATIVE_EXIT {exit:?}");
    assert_eq!(exit, Some(0));
    assert_eq!(job.limits().unwrap(), limits);
    assert!(matches!(listener.accept(), Err(e) if e.kind() == std::io::ErrorKind::WouldBlock));
    positive_control(&listener);
    no_loopback_exemption(&sid);
    drop(process);
    drop(launch);
    drop(job);
    drop(output);
    drop(error);
    drop(input);
    guard.0.take().unwrap().delete().unwrap();
    assert_eq!(inventory(&root), before);
    assert!(!root.join("never-created.txt").exists());
    let stderr = read(&error_path, LIMIT);
    let kind = startup_stderr_kind(&stderr, &exe);
    println!("SEARX_NATIVE_STDERR bytes={} kind={kind:?}", stderr.len());
    assert!(kind.is_some(), "unexpected fixed SearXNG preflight stderr");
    assert!(read(&output_path, LIMIT).starts_with(b"SEARX_NATIVE_CONTROLS_OBSERVED "));
    println!("NOVA10_FIXED_SEARXNG_WINDOWS_CONTROLS_PASS");
}
