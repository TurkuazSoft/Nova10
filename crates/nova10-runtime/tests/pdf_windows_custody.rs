// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/pdf_windows_custody.rs
// Amac: Sabit PDF parser için AppContainer ve Job aday kabulü.
// Modul - Rust Test | BURAK DEV STANDARD
//! Explicit synthetic QA, not a product or arbitrary document execution route.
#![cfg(windows)]

use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    env,
    fs::{self, File},
    io::{Read, Write},
    net::{Ipv4Addr, TcpListener, TcpStream},
    os::windows::fs::MetadataExt,
    path::{Path, PathBuf},
    time::{Duration, Instant},
};
use win_custody::{
    current_user_sid_string, AppContainerProfile, Job, JobLimits, Launch, SecurityDescriptor,
    WaitOutcome,
};

const CAP: u64 = 4 * 1024 * 1024;
const FIXTURE_SHA: &str = "f2c5aadf2b53ee2a80758bc79982eaf4bc3b7b43340dfefded425103d205172b";
const WHEEL_SHA: &str = "50c057d2928b337757944aff50d9da4f72666381f9f94f3684f490f1380bd3f7";

fn required(key: &str) -> String {
    env::var(key).unwrap_or_else(|_| panic!("missing fixed QA field {key}"))
}
fn digest(data: &[u8]) -> String {
    format!("{:x}", Sha256::digest(data))
}
fn read(path: &Path, cap: u64) -> Vec<u8> {
    let m = fs::symlink_metadata(path).expect("fixed metadata");
    assert!(m.is_file() && !m.file_type().is_symlink() && m.file_attributes() & 0x400 == 0);
    assert!(m.len() <= cap);
    let mut data = Vec::new();
    File::open(path)
        .unwrap()
        .take(cap + 1)
        .read_to_end(&mut data)
        .unwrap();
    assert_eq!(m.len(), data.len() as u64);
    data
}
fn inventory(root: &Path) -> BTreeMap<String, String> {
    let m = fs::symlink_metadata(root).unwrap();
    assert!(m.is_dir() && !m.file_type().is_symlink() && m.file_attributes() & 0x400 == 0);
    let mut files = BTreeMap::new();
    let mut total = 0_u64;
    for entry in fs::read_dir(root).unwrap() {
        let entry = entry.unwrap();
        let name = entry.file_name().into_string().expect("fixed ASCII file");
        assert!(
            !name.is_empty()
                && name.len() <= 128
                && name
                    .bytes()
                    .all(|c| c.is_ascii_alphanumeric() || b"._-".contains(&c))
        );
        let data = read(&entry.path(), 32 * 1024 * 1024);
        total += data.len() as u64;
        assert!(total <= 100 * 1024 * 1024 && files.len() < 128);
        assert!(files.insert(name, digest(&data)).is_none());
    }
    files
}
// CPython v3.14.11 Modules/getpath.py:417-424 permits the existing
// executable when realpath is denied by an ACL. Only this exact startup
// warning, for our pinned executable, is classified. No other stderr is
// accepted, and all native custody and fixture checks remain mandatory.
fn startup_stderr_kind(bytes: &[u8], executable: &Path) -> Option<&'static str> {
    if bytes.is_empty() {
        return Some("empty");
    }
    let message = std::str::from_utf8(bytes).ok()?;
    let line = message
        .strip_suffix("\r\n")
        .or_else(|| message.strip_suffix('\n'))?;
    let path = line.strip_prefix("Failed to find real location of ")?;
    let expected = executable.to_str()?;
    let path = path.strip_prefix(r"\\?\").unwrap_or(path);
    let expected = expected.strip_prefix(r"\\?\").unwrap_or(expected);
    if path.chars().any(char::is_control) || !path.eq_ignore_ascii_case(expected) {
        return None;
    }
    Some("pinned_executable_realpath_warning")
}

#[test]
fn exact_startup_stderr_classification() {
    let executable = Path::new(r"C:\fixed\runtime\python.exe");
    let warning = b"Failed to find real location of C:\\fixed\\runtime\\python.exe\r\n";
    assert_eq!(startup_stderr_kind(b"", executable), Some("empty"));
    assert_eq!(
        startup_stderr_kind(warning, executable),
        Some("pinned_executable_realpath_warning")
    );
    for invalid in [
        b"Failed to find real location of C:\\other\\python.exe\r\n".as_slice(),
        b"Failed to find real location of C:\\fixed\\runtime\\python.exe\nTraceback\n",
        b"Failed to find real location of C:\\fixed\\runtime\\python.exe",
        b"\xff",
    ] {
        assert_eq!(startup_stderr_kind(invalid, executable), None);
    }
}

struct Profile(Option<AppContainerProfile>);
impl Drop for Profile {
    fn drop(&mut self) {
        if let Some(p) = self.0.take() {
            let _ = p.delete();
        }
    }
}
#[test]
#[ignore = "only explicit fixed synthetic Windows PDF fixture runner"]
fn fixed_pdf_native_custody() {
    assert_eq!(required("NOVA10_PDF_NATIVE_QA"), "fixed-synthetic-only");
    let parent = PathBuf::from(required("NOVA10_PDF_QA_ROOT"));
    let root = parent.join("runtime");
    let input_path = parent.join("fixture.pdf");
    let sha = digest(&read(&input_path, 64 * 1024));
    assert_eq!(sha, FIXTURE_SHA);
    let before = inventory(&root);
    let expected_bytes = read(&parent.join("inventory.tsv"), 32 * 1024);
    assert_eq!(
        digest(&expected_bytes),
        required("NOVA10_PDF_INVENTORY_SHA")
    );
    let expected: BTreeMap<_, _> = std::str::from_utf8(&expected_bytes)
        .unwrap()
        .lines()
        .map(|l| {
            let (hash, name) = l.split_once('\t').unwrap();
            (name.to_owned(), hash.to_owned())
        })
        .collect();
    assert_eq!(before, expected);
    assert_eq!(before.get("pypdf.whl").map(String::as_str), Some(WHEEL_SHA));
    assert_eq!(
        read(&root.join("outside.txt"), 1024),
        b"synthetic host sentinel"
    );
    assert!(!root.join("never-created.txt").exists());

    let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).unwrap();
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

    let mut random = [0u8; 16];
    getrandom::fill(&mut random).expect("fixed profile entropy");
    let name = format!("Nova10.PdfQA.{:032x}", u128::from_be_bytes(random));
    let profile = AppContainerProfile::create_or_open(&name, &name, &name).unwrap();
    assert!(profile.was_created());
    let mut guard = Profile(Some(profile));
    let profile = guard.0.as_ref().unwrap();
    let sid = profile.sid_string().unwrap();
    let owner = current_user_sid_string().unwrap();
    assert!(sid.starts_with("S-1-15-2-") && owner.starts_with("S-1-"));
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

    let output_path = parent.join("stdout");
    let error_path = parent.join("stderr");
    let input = File::open(&input_path).unwrap();
    let output = File::create_new(&output_path).unwrap();
    let error = File::create_new(&error_path).unwrap();
    let limits = JobLimits::new()
        .kill_on_close(true)
        .active_processes(1)
        .process_memory(256 * 1024 * 1024);
    let job = Job::create(&limits).unwrap();
    assert_eq!(job.limits().unwrap(), limits);
    let mut launch = Launch::new(root.join("python.exe"));
    launch
        .arg("-I")
        .arg("-B")
        .arg("pdf_windows_guest.py")
        .arg(addr.port().to_string())
        .app_container(profile)
        .current_dir(&root)
        .env_clear()
        .env("SystemRoot", required("SystemRoot"))
        .env("LOCALAPPDATA", required("LOCALAPPDATA"))
        .env("NOVA10_PDF_FIXTURE_SHA", FIXTURE_SHA)
        .stdin(&input)
        .stdout(&output)
        .stderr(&error);
    let suspended = launch
        .spawn_suspended_in_job(&job)
        .expect("fixed suspended PDF parser");
    assert_eq!(
        suspended.process().wait(Some(Duration::ZERO)).unwrap(),
        WaitOutcome::TimedOut
    );
    assert!(suspended.process().is_app_container().unwrap());
    assert!(!suspended
        .process()
        .has_capability("internetClient")
        .unwrap());
    assert!(launch.spawn_suspended_in_job(&job).is_err());
    assert_eq!(job.limits().unwrap(), limits);
    let process = suspended.resume().unwrap();
    let deadline = Instant::now() + Duration::from_secs(25);
    loop {
        let oversize = [&output_path, &error_path]
            .iter()
            .any(|p| fs::metadata(p).unwrap().len() > CAP);
        if oversize || Instant::now() >= deadline {
            job.terminate(78).unwrap();
            assert_eq!(
                process.wait(Some(Duration::from_secs(5))).unwrap(),
                WaitOutcome::Signaled
            );
            panic!("fixed PDF worker exceeded cap or deadline");
        }
        if process.wait(Some(Duration::from_millis(20))).unwrap() == WaitOutcome::Signaled {
            break;
        }
    }
    let exit_code = process.exit_code().unwrap();
    if exit_code != Some(0) {
        let diagnostic = read(&error_path, CAP);
        let diagnostic = String::from_utf8_lossy(&diagnostic);
        let categories = [
            "ModuleNotFoundError",
            "ImportError",
            "PermissionError",
            "FileNotFoundError",
            "Fatal Python error",
            "MemoryError",
            "OSError",
            "RuntimeError",
            "Traceback",
        ];
        println!(
            "PDF_QA_CHILD_EXIT {:?} stderr_categories={:?}",
            exit_code,
            categories
                .iter()
                .filter(|name| diagnostic.contains(**name))
                .collect::<Vec<_>>()
        );
    }
    assert_eq!(exit_code, Some(0));
    assert_eq!(job.limits().unwrap(), limits);
    assert!(matches!(listener.accept(), Err(e) if e.kind() == std::io::ErrorKind::WouldBlock));
    drop(process);
    drop(launch);
    drop(job);
    drop(output);
    drop(error);
    drop(input);
    guard.0.take().unwrap().delete().unwrap();
    assert_eq!(inventory(&root), before);
    assert_eq!(digest(&read(&input_path, 64 * 1024)), FIXTURE_SHA);
    let stderr = read(&error_path, CAP);
    let kind = startup_stderr_kind(&stderr, &root.join("python.exe"));
    println!("PDF_QA_STDERR bytes={} kind={kind:?}", stderr.len());
    assert!(kind.is_some(), "unexpected fixed synthetic worker stderr");
    // Host verifies exact receipt in Python orchestrator; no document text logged.
    assert!(!read(&output_path, CAP).is_empty());
    println!("NOVA10_FIXED_PDF_WINDOWS_CUSTODY_PASS");
}

// Shared fixed CPython custody helpers; independently invoked QA case.
#[path = "fixtures/searxng_windows_probe.rs"]
mod searxng_windows_probe;
