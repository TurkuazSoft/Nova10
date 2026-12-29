// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/rust_wasi_custody.rs
// Amac: Rust sahipliginde sabit WASI QA child ve Windows creation-time Job
// Modul - Rust Test | BURAK DEV STANDARD
//! Only an ignored, explicit CI fixture. No product launch entrypoint or model input.
#![cfg(all(feature = "experimental-auth", any(windows, target_os = "linux")))]

use nova10_runtime::sandbox::coding_plan::{
    bind, ConfirmationError, ConfirmedRun, RunScope, SnapshotFile, DEADLINE_MS,
};
use nova10_runtime::sandbox::coding_report::{parse_report, ExitKind};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    env,
    fs::{self, File, Metadata},
    io::{self, Read},
    path::{Path, PathBuf},
    time::{Duration, Instant},
};

const FIXED_SOURCE: &[u8] = b"result = sum(i*i for i in range(10))\n";
const ALPHA_SOURCE: &[u8] = b"result = sum(i*i for i in range(10))\nprint('alpha', result)\n";
const BETA_SOURCE: &[u8] = b"result = sum(map(ord, 'Nova10'))\nprint('beta', result)\n";
const REPORT_NORMAL: &[u8] = b"print('Nova10 code test')\n";
const REPORT_EXCEPTION: &[u8] = b"raise ValueError('fixed test error')\n";
const REPORT_DENIED: &[u8] = br#"for p,m in (('/outside.txt','rb'),('/input/source.py','wb')):
    try: open(p,m).close()
    except OSError: print('file denied')
    else: raise RuntimeError('unexpected access')
try:
    import socket
    socket.socket()
except (ImportError,OSError): print('socket denied')
else: raise RuntimeError('unexpected socket')
"#;
const REPORT_OUTPUT: &[u8] = b"print('x' * 5000)\n";
const REPORT_FUEL: &[u8] = b"while True: pass\n";
const OUTPUT_LIMIT: u64 = 4608;
const MAX_FILE: u64 = 64 * 1024 * 1024;
const MAX_TOTAL: u64 = 192 * 1024 * 1024;
const MAX_ENTRIES: usize = 1000;
#[cfg(windows)]
const EXE_NAME: &str = "fixed-wasi-probe.exe";
#[cfg(target_os = "linux")]
const EXE_NAME: &str = "fixed-wasi-probe";

fn required(key: &str) -> String {
    env::var(key).unwrap_or_else(|_| panic!("required fixed QA field: {key}"))
}

fn digest(data: &[u8]) -> String {
    let value = Sha256::digest(data);
    hex_digest(&value)
}

fn hex_digest(bytes: &[u8]) -> String {
    const HEX: &[u8] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for &byte in bytes {
        out.push(HEX[(byte >> 4) as usize] as char);
        out.push(HEX[(byte & 15) as usize] as char);
    }
    out
}

fn plain(info: &Metadata) -> bool {
    if info.file_type().is_symlink() {
        return false;
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if info.file_attributes() & 0x400 != 0 {
            return false;
        }
    }
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::fs::MetadataExt;
        if info.is_file() && info.nlink() != 1 {
            return false;
        }
    }
    info.is_file() || info.is_dir()
}

fn read_file(path: &Path, cap: u64) -> Vec<u8> {
    let metadata = fs::symlink_metadata(path).expect("fixed file metadata");
    assert!(plain(&metadata) && metadata.is_file() && metadata.len() <= cap);
    let mut content = Vec::new();
    File::open(path)
        .expect("fixed file open")
        .take(cap + 1)
        .read_to_end(&mut content)
        .expect("fixed file read");
    assert_eq!(content.len() as u64, metadata.len());
    content
}

fn relative_ok(path: &str) -> bool {
    let allowed = path == EXE_NAME
        || path == "wasmtime.dll"
        || path == "libwasmtime.so"
        || path == "fixture/input/source.py"
        || path == "fixture/outside.txt"
        || path.starts_with("fixture/runtime/");
    allowed
        && path.len() <= 360
        && path.split('/').all(|p| {
            !p.is_empty()
                && p != "."
                && p != ".."
                && p.bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"_-.+ ".contains(&b))
                && !p.ends_with(['.', ' '])
        })
}

fn inventory(root: &Path) -> BTreeMap<String, String> {
    fn visit(root: &Path, path: &Path, result: &mut BTreeMap<String, String>, total: &mut u64) {
        let info = fs::symlink_metadata(path).expect("fixed tree entry");
        assert!(plain(&info), "non-plain staging entry");
        if info.is_dir() {
            for child in fs::read_dir(path).expect("fixed tree directory") {
                visit(
                    root,
                    &child.expect("fixed tree member").path(),
                    result,
                    total,
                );
            }
        } else {
            let relative = path
                .strip_prefix(root)
                .expect("fixed relative entry")
                .components()
                .map(|c| c.as_os_str().to_str().expect("fixed ASCII entry"))
                .collect::<Vec<_>>()
                .join("/");
            assert!(relative_ok(&relative), "unexpected fixed fixture file");
            *total += info.len();
            assert!(*total <= MAX_TOTAL && result.len() < MAX_ENTRIES);
            assert!(result
                .insert(relative, digest(&read_file(path, MAX_FILE)))
                .is_none());
        }
    }
    let mut result = BTreeMap::new();
    visit(root, root, &mut result, &mut 0);
    result
}

fn expected_inventory(parent: &Path) -> BTreeMap<String, String> {
    let raw = read_file(&parent.join("rust-inventory.tsv"), 256 * 1024);
    assert_eq!(digest(&raw), required("NOVA10_RUST_QA_INVENTORY_SHA"));
    let mut rows = BTreeMap::new();
    for line in std::str::from_utf8(&raw).expect("inventory UTF8").lines() {
        let (file_hash, path) = line.split_once('\t').expect("fixed inventory row");
        assert!(
            file_hash.len() == 64
                && file_hash
                    .bytes()
                    .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
                && relative_ok(path)
        );
        assert!(rows
            .insert(path.to_string(), file_hash.to_string())
            .is_none());
    }
    assert!(!rows.is_empty() && rows.len() <= MAX_ENTRIES);
    rows
}

fn size_ok(stdout: &Path, stderr: &Path) -> bool {
    [stdout, stderr]
        .iter()
        .all(|p| fs::metadata(p).is_ok_and(|m| m.len() <= OUTPUT_LIMIT))
}

#[cfg(windows)]
fn run_platform(
    root: &Path,
    parent: &Path,
    port: u16,
    stdout: &Path,
    stderr: &Path,
    approved_source: Option<&str>,
) {
    use win_custody::{current_user_sid_string, SecurityDescriptor};
    use win_custody::{AppContainerProfile, Job, JobLimits, Launch, WaitOutcome};

    struct Profile(Option<AppContainerProfile>);
    impl Drop for Profile {
        fn drop(&mut self) {
            if let Some(p) = self.0.take() {
                let _ = p.delete();
            }
        }
    }

    let mut random = [0_u8; 16];
    getrandom::fill(&mut random).expect("fixed profile entropy");
    let name = format!("Nova10.Test.{:032x}", u128::from_be_bytes(random));
    let profile =
        AppContainerProfile::create_or_open(&name, &name, &name).expect("fixed profile create");
    assert!(profile.was_created(), "profile must be new");
    let mut guard = Profile(Some(profile));
    let profile = guard.0.as_ref().expect("fixed profile live");
    let sid = profile.sid_string().expect("fixed profile SID");
    let host = current_user_sid_string().expect("fixed host SID");
    assert!(sid.starts_with("S-1-15-2-") && host.starts_with("S-1-"));
    let readonly = SecurityDescriptor::from_sddl(&format!(
        "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{host})(A;OICI;GRGX;;;{sid})"
    ))
    .expect("fixed readonly DACL");
    readonly
        .apply_to_tree(root, true)
        .expect("fixed readonly tree");
    let denied = SecurityDescriptor::from_sddl(&format!("D:P(A;;FA;;;SY)(A;;FA;;;{host})"))
        .expect("fixed outside DACL");
    denied
        .apply_to_tree(&root.join("fixture/outside.txt"), true)
        .expect("fixed outside ACL");

    // Open only these synthetic host output/input handles; no ambient handles.
    let stdin_path = parent.join("rust-stdin");
    File::create_new(&stdin_path).expect("fixed empty stdin");
    let input = File::open(stdin_path).expect("fixed stdin reopen");
    let output = File::create_new(stdout).expect("fixed stdout");
    let error = File::create_new(stderr).expect("fixed stderr");
    let limits = JobLimits::new()
        .kill_on_close(true)
        .active_processes(1)
        .process_memory(512 * 1024 * 1024);
    let job = Job::create(&limits).expect("fixed native job");
    assert_eq!(job.limits().expect("fixed job readback"), limits);
    let mut launch = Launch::new(root.join(EXE_NAME));
    launch
        .arg(port.to_string())
        .app_container(profile)
        .current_dir(root)
        .env_clear()
        .env("SystemRoot", required("SystemRoot"))
        .env("LOCALAPPDATA", required("LOCALAPPDATA"))
        .env("NOVA10_QA_EXPECTED_APP_SID", &sid)
        .stdin(&input)
        .stdout(&output)
        .stderr(&error);
    if let Some(hash) = approved_source {
        launch.arg(hash);
    }
    let suspended = launch
        .spawn_suspended_in_job(&job)
        .expect("fixed suspended job child");
    assert_eq!(
        suspended.process().wait(Some(Duration::ZERO)).unwrap(),
        WaitOutcome::TimedOut
    );
    assert!(suspended
        .process()
        .is_app_container()
        .expect("fixed suspended token"));
    assert!(!suspended
        .process()
        .has_capability("internetClient")
        .expect("fixed named cap control"));
    assert_eq!(job.limits().expect("fixed job second readback"), limits);
    // The trusted C program additionally checks its own exact profile SID,
    // primary token, empty capabilities and job before invoking Wasmtime.
    assert!(
        launch.spawn_suspended_in_job(&job).is_err(),
        "job admitted a second process"
    );
    let process = suspended.resume().expect("trusted C fixture resume");
    let deadline = Instant::now() + Duration::from_millis(DEADLINE_MS);
    loop {
        if !size_ok(stdout, stderr) || Instant::now() >= deadline {
            job.terminate(78).expect("bounded job termination");
            assert_eq!(
                process.wait(Some(Duration::from_secs(5))).unwrap(),
                WaitOutcome::Signaled
            );
            panic!("fixed child output or deadline exceeded");
        }
        if process
            .wait(Some(Duration::from_millis(20)))
            .expect("fixed job wait")
            == WaitOutcome::Signaled
        {
            break;
        }
    }
    assert_eq!(process.exit_code().expect("fixed exit code"), Some(0));
    assert!(size_ok(stdout, stderr));
    assert_eq!(job.limits().expect("fixed final job readback"), limits);
    drop(process);
    drop(launch);
    drop(job);
    drop(output);
    drop(error);
    drop(input);
    guard
        .0
        .take()
        .expect("fixed profile ownership")
        .delete()
        .expect("fixed profile delete");
    println!("RUST_WASI_WINDOWS_CUSTODY_PASS");
}

#[cfg(target_os = "linux")]
fn run_platform(
    root: &Path,
    _parent: &Path,
    port: u16,
    stdout: &Path,
    stderr: &Path,
    approved_source: Option<&str>,
) {
    use nova10_runtime::child::OwnedChild;
    use std::{
        os::fd::AsRawFd,
        process::{Command, Stdio},
        thread,
    };

    // Rust std File opens CLOEXEC. Use a high, real synthetic fd and verify
    // the flag in procfs; the trusted C host separately sees EBADF after exec.
    let handles: Vec<_> = (0..140)
        .map(|_| File::open(root.join("fixture/outside.txt")).expect("fixed fd"))
        .collect();
    let fd = handles.last().expect("fixed fd").as_raw_fd();
    assert!(fd >= 128);
    let fdinfo = fs::read_to_string(format!("/proc/self/fdinfo/{fd}")).expect("fixed fdinfo");
    let flags = fdinfo
        .lines()
        .find_map(|line| line.strip_prefix("flags:"))
        .expect("fixed fd flags");
    let flags = u64::from_str_radix(flags.trim(), 8).expect("fixed fd flags octal");
    assert_ne!(flags & 0o2000000, 0, "fixed descriptor not CLOEXEC");
    let mut cmd = Command::new(root.join(EXE_NAME));
    cmd.args([port.to_string(), fd.to_string()])
        .current_dir(root)
        .env_clear()
        .env("PATH", "/usr/bin:/bin")
        .env("LANG", "C.UTF-8")
        .env("NOVA10_WASI_QA_SYNTHETIC", "must-not-be-inherited")
        .stdin(Stdio::null())
        .stdout(File::create_new(stdout).expect("fixed stdout"))
        .stderr(File::create_new(stderr).expect("fixed stderr"));
    if let Some(hash) = approved_source {
        cmd.arg(hash);
    }
    let mut child = OwnedChild::adopt(cmd.spawn().expect("fixed C host child"));
    let deadline = Instant::now() + Duration::from_millis(DEADLINE_MS);
    loop {
        if !size_ok(stdout, stderr) || Instant::now() >= deadline {
            child
                .terminate_and_reap()
                .expect("bounded child termination");
            panic!("fixed child output or deadline exceeded");
        }
        if let Some(exit) = child.poll_exit().expect("fixed child wait") {
            assert!(exit.success(), "fixed native child rejected");
            break;
        }
        thread::sleep(Duration::from_millis(20));
    }
    assert!(size_ok(stdout, stderr));
    println!("RUST_WASI_LINUX_CUSTODY_PASS");
}

#[test]
#[ignore = "requires exact pinned synthetic CI fixture prepared by verify_rust_wasi_custody.py"]
fn verified_fixed_guest_rust_owned() -> io::Result<()> {
    assert_eq!(required("NOVA10_RUST_WASI_QA"), "fixed-synthetic-qa-v1");
    let root = PathBuf::from(required("NOVA10_RUST_QA_STAGE"));
    assert!(root.is_absolute() && root.file_name().is_some_and(|n| n == "rust-stage"));
    let parent = root.parent().expect("fixed parent");
    assert!(parent
        .file_name()
        .and_then(|n| n.to_str())
        .is_some_and(|n| n.starts_with("nova10-python-readonly-")));
    assert!(plain(&fs::symlink_metadata(parent)?) && plain(&fs::symlink_metadata(&root)?));
    let expected = expected_inventory(parent);
    assert_eq!(inventory(&root), expected);
    let source = read_file(&root.join("fixture/input/source.py"), 16384);
    let approved_case = env::var("NOVA10_RUST_QA_APPROVED_CASE").ok();
    let expected_source = match approved_case.as_deref() {
        None => FIXED_SOURCE,
        Some("alpha") => ALPHA_SOURCE,
        Some("beta") => BETA_SOURCE,
        Some("report-normal") => REPORT_NORMAL,
        Some("report-exception") => REPORT_EXCEPTION,
        Some("report-denied") => REPORT_DENIED,
        Some("report-output") => REPORT_OUTPUT,
        Some("report-fuel") => REPORT_FUEL,
        _ => panic!("unknown fixed QA case"),
    };
    assert_eq!(source, expected_source);
    let exe_hash = expected.get(EXE_NAME).expect("fixed adapter digest");
    #[cfg(windows)]
    let library = "wasmtime.dll";
    #[cfg(target_os = "linux")]
    let library = "libwasmtime.so";
    let lib_hash = expected.get(library).expect("fixed library digest");
    let adapter_hash =
        digest(format!("nova10.fixed-wasi-adapter.v1\n{exe_hash}\n{lib_hash}").as_bytes());
    let runtime_hash = required("NOVA10_RUST_QA_GUEST_SHA");
    assert_eq!(
        runtime_hash,
        "95eca89b12118b6fbc95642b8a012fdd122b31bf152080614d165b5480e340e6"
    );
    assert_eq!(
        expected
            .get("fixture/runtime/python.wasm")
            .map(String::as_str),
        Some("ae8e09fbcd6fe5dd9a11244649146c1100325a89155273a1b4c0763c09f820d0")
    );
    let conversation = required("NOVA10_RUST_QA_CONVERSATION");
    let revision = required("NOVA10_RUST_QA_REVISION");
    let manifest = required("NOVA10_RUST_QA_MANIFEST_SHA");
    let scope = RunScope {
        conversation: &conversation,
        revision: &revision,
        manifest_sha256: &manifest,
        entrypoint: "source.py",
        runtime_sha256: &runtime_hash,
        adapter_sha256: &adapter_hash,
    };
    let actual = bind(
        &scope,
        &[SnapshotFile {
            path: "source.py",
            source: &source,
        }],
    )
    .unwrap();
    assert_eq!(
        hex_digest(&actual.digest_bytes()),
        required("NOVA10_RUST_QA_PLAN_SHA")
    );
    let changed = bind(
        &scope,
        &[SnapshotFile {
            path: "source.py",
            source: b"result=1\n",
        }],
    )
    .unwrap();
    assert_ne!(actual, changed, "tampered source plan accepted");
    let port: u16 = required("NOVA10_RUST_QA_PORT")
        .parse()
        .expect("fixed loopback port");
    assert!(port >= 1024);
    let stdout = parent.join("rust-stdout");
    let stderr = parent.join("rust-stderr");
    assert!(!stdout.exists() && !stderr.exists());
    let source_hash = digest(&source);
    if approved_case.is_some() {
        // Synthetic, explicit user confirmation of the exact test plan only.
        assert_eq!(
            required("NOVA10_RUST_QA_CONFIRMED_PLAN_SHA"),
            hex_digest(&actual.digest_bytes())
        );
        let now = Instant::now();
        let mut stale = ConfirmedRun::issue(actual, actual.digest_bytes(), now).unwrap();
        assert_eq!(stale.consume(changed, now), Err(ConfirmationError::Changed));
        assert_eq!(stale.consume(actual, now), Err(ConfirmationError::Consumed));
        println!("RUST_WASI_OWNER_CHANGED_REFUSED");
        let mut confirmed = ConfirmedRun::issue(actual, actual.digest_bytes(), now).unwrap();
        confirmed
            .consume(actual, Instant::now())
            .expect("fixed synthetic owner permit");
        run_platform(&root, parent, port, &stdout, &stderr, Some(&source_hash));
        assert_eq!(
            confirmed.consume(actual, Instant::now()),
            Err(ConfirmationError::Consumed)
        );
        println!("RUST_WASI_OWNER_ONE_SHOT_PASS");
    } else {
        run_platform(&root, parent, port, &stdout, &stderr, None);
    }
    assert_eq!(inventory(&root), expected, "fixed staged tree changed");
    let out = read_file(&stdout, OUTPUT_LIMIT);
    if let Some(case) = approved_case
        .as_deref()
        .filter(|c| c.starts_with("report-"))
    {
        let marker = b"NOVA10_WASI_REPORT_V1 ";
        let start = out
            .windows(marker.len())
            .position(|v| v == marker)
            .expect("native report frame");
        let report = parse_report(&out[start..]).expect("native framed result");
        match case {
            "report-normal" => {
                assert_eq!(report.kind, ExitKind::Exit(0));
                assert_eq!(report.stdout, b"Nova10 code test\n");
                assert!(report.stderr.is_empty());
            }
            "report-exception" => {
                assert_eq!(report.kind, ExitKind::Exit(1));
                assert!(report.stdout.is_empty());
                let needle = b"ValueError: fixed test error";
                assert!(report.stderr.windows(needle.len()).any(|v| v == needle));
            }
            "report-denied" => {
                assert_eq!(report.kind, ExitKind::Exit(0));
                assert_eq!(report.stdout, b"file denied\nfile denied\nsocket denied\n");
                assert!(report.stderr.is_empty());
            }
            "report-output" => assert_eq!(report.kind, ExitKind::OutputLimit),
            "report-fuel" => assert_eq!(report.kind, ExitKind::FuelLimit),
            _ => panic!("unknown fixed report case"),
        }
        println!("RUST_WASI_NATIVE_RESULT_FRAME_PASS");
    } else {
        assert!(out
            .windows(b"PYTHON_READONLY_PASS".len())
            .any(|w| w == b"PYTHON_READONLY_PASS"));
    }
    assert!(read_file(&stderr, OUTPUT_LIMIT).is_empty());
    println!("RUST_WASI_SNAPSHOT_BINDING_PASS");
    println!("RUST_WASI_FIXED_CUSTODY_RECEIPT_PASS");
    Ok(())
}
