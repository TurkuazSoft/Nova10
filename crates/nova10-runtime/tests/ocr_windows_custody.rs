// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/ocr_windows_custody.rs
// Amac: Sabit PNG icin native Tesseract AppContainer/Job aday kaniti.
// Modul - Rust Test | BURAK DEV STANDARD
//! Fixed synthetic QA only. No product endpoint, document access, or tool authority.
#![cfg(windows)]

use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    env,
    fs::{self, File},
    io::{Read, Write},
    os::windows::fs::MetadataExt,
    path::{Path, PathBuf},
    time::{Duration, Instant},
};
use win_custody::{
    current_user_sid_string, AppContainerProfile, Job, JobLimits, Launch, SecurityDescriptor,
    WaitOutcome,
};

const PNG_SHA: &str = "db6f93700c10ed732b176cae3f306247127e957f4b5fcf6e3d8e021959ed8f46";
const ENG_SHA: &str = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2";
const TUR_SHA: &str = "7393381111e1152420fc4092cb44eef4237580d21b92bf30d7d221aad192c6b7";
const OUTPUT_LIMIT: u64 = 8192;
const STDERR_LIMIT: u64 = 4096;

fn required(key: &str) -> String {
    env::var(key).unwrap_or_else(|_| panic!("missing fixed QA field {key}"))
}

fn digest(data: &[u8]) -> String {
    format!("{:x}", Sha256::digest(data))
}

fn bounded(path: &Path, maximum: u64) -> Vec<u8> {
    let m = fs::symlink_metadata(path).expect("fixed metadata");
    assert!(m.is_file() && m.file_attributes() & 0x400 == 0);
    assert!(m.len() <= maximum);
    let mut data = Vec::new();
    File::open(path)
        .unwrap()
        .take(maximum + 1)
        .read_to_end(&mut data)
        .unwrap();
    assert_eq!(data.len() as u64, m.len());
    data
}

fn write_new(path: &Path, data: &[u8]) {
    File::create_new(path).unwrap().write_all(data).unwrap();
}

fn inventory(root: &Path) -> BTreeMap<String, String> {
    let m = fs::symlink_metadata(root).unwrap();
    assert!(m.is_dir() && m.file_attributes() & 0x400 == 0);
    let mut result = BTreeMap::new();
    for entry in fs::read_dir(root).unwrap() {
        let entry = entry.unwrap();
        let name = entry.file_name().into_string().unwrap();
        assert!(matches!(
            name.as_str(),
            "tesseract.exe" | "eng.traineddata" | "tur.traineddata"
        ));
        assert!(result
            .insert(name, digest(&bounded(&entry.path(), 64 * 1024 * 1024)))
            .is_none());
    }
    assert_eq!(result.len(), 3);
    result
}

struct Stage(PathBuf);

impl Drop for Stage {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

struct Profile(Option<AppContainerProfile>);

impl Drop for Profile {
    fn drop(&mut self) {
        if let Some(profile) = self.0.take() {
            let _ = profile.delete();
        }
    }
}

fn output_ok(stdout: &Path, stderr: &Path) -> bool {
    fs::metadata(stdout).is_ok_and(|m| m.len() <= OUTPUT_LIMIT)
        && fs::metadata(stderr).is_ok_and(|m| m.len() <= STDERR_LIMIT)
}

#[test]
#[ignore = "explicit pinned synthetic Windows OCR candidate only"]
fn fixed_png_native_custody() {
    assert_eq!(required("NOVA10_OCR_NATIVE_QA"), "fixed-png-only");
    // The executable comes from the exact pinned static CI build after PE
    // import/version checks. The fixture and language data are immutable pins.
    let exe = PathBuf::from(required("NOVA10_OCR_QA_ENGINE"));
    let models = PathBuf::from(required("NOVA10_OCR_QA_MODELS"));
    let png = PathBuf::from(required("NOVA10_OCR_QA_PNG"));
    assert!(exe.is_absolute() && models.is_absolute() && png.is_absolute());
    let engine = bounded(&exe, 64 * 1024 * 1024);
    let eng = bounded(&models.join("eng.traineddata"), 16 * 1024 * 1024);
    let tur = bounded(&models.join("tur.traineddata"), 16 * 1024 * 1024);
    let data = bounded(&png, 4 * 1024 * 1024);
    let expected_engine = required("NOVA10_OCR_QA_ENGINE_SHA256");
    assert_eq!(digest(&engine), expected_engine);
    assert_eq!(digest(&eng), ENG_SHA);
    assert_eq!(digest(&tur), TUR_SHA);
    assert_eq!(digest(&data), PNG_SHA);
    let before = BTreeMap::from([
        ("tesseract.exe".to_owned(), expected_engine),
        ("eng.traineddata".to_owned(), ENG_SHA.to_owned()),
        ("tur.traineddata".to_owned(), TUR_SHA.to_owned()),
    ]);
    let mut nonce = [0u8; 16];
    getrandom::fill(&mut nonce).unwrap();
    let nonce = format!("{:032x}", u128::from_be_bytes(nonce));
    let parent = fs::canonicalize(env::temp_dir())
        .unwrap()
        .join(format!("nova10-ocr-{nonce}"));
    fs::create_dir(&parent).unwrap();
    let stage = Stage(parent);
    let owner = current_user_sid_string().unwrap();
    assert!(owner.starts_with("S-1-"));
    SecurityDescriptor::from_sddl(&format!("D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{owner})"))
        .unwrap()
        .apply_to_tree(&stage.0, true)
        .unwrap();
    let root = stage.0.join("runtime");
    fs::create_dir(&root).unwrap();
    write_new(&root.join("tesseract.exe"), &engine);
    write_new(&root.join("eng.traineddata"), &eng);
    write_new(&root.join("tur.traineddata"), &tur);
    let input_path = stage.0.join("input");
    write_new(&input_path, &data);
    assert_eq!(inventory(&root), before);

    let name = format!("Nova10.OcrQA.{nonce}");
    let profile = AppContainerProfile::create_or_open(&name, &name, &name).unwrap();
    assert!(profile.was_created());
    let mut guard = Profile(Some(profile));
    let profile = guard.0.as_ref().unwrap();
    let sid = profile.sid_string().unwrap();
    assert!(sid.starts_with("S-1-15-2-"));
    SecurityDescriptor::from_sddl(&format!(
        "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{owner})(A;OICI;GRGX;;;{sid})"
    ))
    .unwrap()
    .apply_to_tree(&root, true)
    .unwrap();
    assert_eq!(inventory(&root), before);

    let input = File::open(&input_path).unwrap();
    let stdout = stage.0.join("stdout");
    let stderr = stage.0.join("stderr");
    let output = File::create_new(&stdout).unwrap();
    let error = File::create_new(&stderr).unwrap();
    let limits = JobLimits::new()
        .kill_on_close(true)
        .active_processes(1)
        .process_memory(256 * 1024 * 1024);
    let job = Job::create(&limits).unwrap();
    assert_eq!(job.limits().unwrap(), limits);
    let staged_exe = root.join("tesseract.exe");
    let mut launch = Launch::new(&staged_exe);
    launch
        .arg("stdin")
        .arg("stdout")
        .arg("--tessdata-dir")
        .arg(".")
        .arg("-l")
        .arg("tur+eng")
        .arg("--psm")
        .arg("6")
        .app_container(profile)
        .current_dir(&root)
        .env_clear()
        .env("SystemRoot", required("SystemRoot"))
        .env("LOCALAPPDATA", required("LOCALAPPDATA"))
        .env("OMP_THREAD_LIMIT", "1")
        .stdin(&input)
        .stdout(&output)
        .stderr(&error);
    let suspended = launch
        .spawn_suspended_in_job(&job)
        .expect("QA_OCR_SUSPENDED_CREATION");
    assert_eq!(
        suspended.process().wait(Some(Duration::ZERO)).unwrap(),
        WaitOutcome::TimedOut
    );
    assert!(suspended.process().is_app_container().unwrap());
    for cap in [
        "internetClient",
        "internetClientServer",
        "privateNetworkClientServer",
    ] {
        assert!(!suspended.process().has_capability(cap).unwrap());
    }
    assert_eq!(
        fs::canonicalize(suspended.process().image_path().unwrap()).unwrap(),
        fs::canonicalize(&staged_exe).unwrap()
    );
    // A second process must fail even while the initial process is suspended.
    assert!(launch.spawn_suspended_in_job(&job).is_err());
    assert_eq!(job.limits().unwrap(), limits);
    let process = suspended.resume().unwrap();
    let deadline = Instant::now() + Duration::from_secs(25);
    loop {
        if Instant::now() >= deadline || !output_ok(&stdout, &stderr) {
            job.terminate(78).unwrap();
            assert_eq!(
                process.wait(Some(Duration::from_secs(5))).unwrap(),
                WaitOutcome::Signaled
            );
            panic!("QA_OCR_NATIVE_DEADLINE_OR_OUTPUT_LIMIT");
        }
        match process.wait(Some(Duration::from_millis(20))).unwrap() {
            WaitOutcome::Signaled => break,
            WaitOutcome::TimedOut => {}
            WaitOutcome::Abandoned => panic!("QA_OCR_NATIVE_WAIT_ABANDONED"),
        }
    }
    assert_eq!(job.limits().unwrap(), limits);
    assert!(output_ok(&stdout, &stderr));
    let exit = process.exit_code().unwrap();
    drop(process);
    drop(launch);
    drop(job);
    drop(output);
    drop(error);
    drop(input);
    guard.0.take().unwrap().delete().unwrap();
    assert_eq!(inventory(&root), before);
    assert_eq!(digest(&bounded(&input_path, 4 * 1024 * 1024)), PNG_SHA);
    let diagnostic = bounded(&stderr, STDERR_LIMIT);
    assert!(
        diagnostic.is_empty(),
        "QA_OCR_NATIVE_STDERR bytes={} sha256={}",
        diagnostic.len(),
        digest(&diagnostic)
    );
    assert_eq!(exit, Some(0));
    let result = bounded(&stdout, OUTPUT_LIMIT);
    let text = std::str::from_utf8(&result).unwrap();
    for expected in [
        "OEM 9807289880",
        "Türkçe: Ön kapı sağ çıtası",
        "İngilizce: FRONT RIGHT DOOR TRIM",
    ] {
        assert!(text.contains(expected), "QA_OCR_NATIVE_FIXED_TEXT");
    }
    fs::remove_dir_all(&stage.0).expect("QA_OCR_NATIVE_STAGE_CLEANUP");
    assert!(!stage.0.exists());
    println!("QA_OCR_NATIVE_FIXED_PNG_CUSTODY_PASS");
}
