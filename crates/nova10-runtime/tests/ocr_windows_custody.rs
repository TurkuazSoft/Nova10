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
    anonymous_pipe, current_user_sid_string, AppContainerProfile, Job, JobLimits, Launch,
    SecurityDescriptor, WaitOutcome,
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
    let png = PathBuf::from(required("NOVA10_OCR_QA_PNG"));
    assert!(png.is_absolute());
    let data = bounded(&png, 4 * 1024 * 1024);
    assert_eq!(digest(&data), PNG_SHA);
    run_native_ocr(&data, false);
    println!("QA_OCR_NATIVE_FIXED_PNG_CUSTODY_PASS");
}

#[test]
#[ignore = "explicit pinned synthetic Windows OCR active-process cancellation only"]
fn fixed_png_native_cancel() {
    assert_eq!(required("NOVA10_OCR_NATIVE_QA"), "fixed-png-cancel");
    let png = PathBuf::from(required("NOVA10_OCR_QA_PNG"));
    assert!(png.is_absolute());
    let data = bounded(&png, 4 * 1024 * 1024);
    assert_eq!(digest(&data), PNG_SHA);
    run_native_ocr(&data, true);
    // A cancelled job must not poison an independent fresh OCR job.
    run_native_ocr(&data, false);
    println!("QA_OCR_NATIVE_FIXED_PNG_CANCEL_PASS");
}

fn run_native_ocr(data: &[u8], cancel: bool) {
    // The executable comes from the exact pinned static CI build after PE
    // import/version checks. The fixture and language data are immutable pins.
    let exe = PathBuf::from(required("NOVA10_OCR_QA_ENGINE"));
    let models = PathBuf::from(required("NOVA10_OCR_QA_MODELS"));
    assert!(exe.is_absolute() && models.is_absolute());
    let engine = bounded(&exe, 64 * 1024 * 1024);
    let eng = bounded(&models.join("eng.traineddata"), 16 * 1024 * 1024);
    let tur = bounded(&models.join("tur.traineddata"), 16 * 1024 * 1024);
    assert!(!data.is_empty() && data.len() <= 8 * 1024 * 1024);
    let input_sha = digest(data);
    let expected_engine = required("NOVA10_OCR_QA_ENGINE_SHA256");
    assert_eq!(digest(&engine), expected_engine);
    assert_eq!(digest(&eng), ENG_SHA);
    assert_eq!(digest(&tur), TUR_SHA);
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
    write_new(&input_path, data);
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

    // For the cancel case, give the actual OCR process only the PNG
    // signature, withholding EOF. No timer race with fast recognition.
    // The rest of the source remains in the immutable host-only fixture.
    let (input, held_writer) = if cancel {
        let (read, write) = anonymous_pipe().unwrap();
        let mut writer = File::from(write);
        writer.write_all(&data[..8]).unwrap();
        (File::from(read), Some(writer))
    } else {
        (File::open(&input_path).unwrap(), None)
    };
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
    if cancel {
        // The actual process has resumed but its input transaction is
        // incomplete. Assert that it is still alive, then terminate the
        // entire owned Job before closing the input writer.
        assert_eq!(
            process.wait(Some(Duration::from_millis(500))).unwrap(),
            WaitOutcome::TimedOut,
            "QA_OCR_CANCEL_CHILD_NOT_ACTIVE"
        );
        assert_eq!(process.exit_code().unwrap(), None);
        job.terminate(79).unwrap();
        assert_eq!(
            process.wait(Some(Duration::from_secs(5))).unwrap(),
            WaitOutcome::Signaled
        );
        assert_eq!(process.exit_code().unwrap(), Some(79));
    }
    let deadline = Instant::now() + Duration::from_secs(25);
    if !cancel {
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
    drop(held_writer);
    guard.0.take().unwrap().delete().unwrap();
    assert_eq!(inventory(&root), before);
    assert_eq!(digest(&bounded(&input_path, 8 * 1024 * 1024)), input_sha);
    if cancel {
        assert_eq!(exit, Some(79));
        assert!(bounded(&stdout, OUTPUT_LIMIT).is_empty());
        // Do not treat any partial output or diagnostic as recognized text.
        let _ = bounded(&stderr, STDERR_LIMIT);
        fs::remove_dir_all(&stage.0).expect("QA_OCR_CANCEL_STAGE_CLEANUP");
        assert!(!stage.0.exists());
        return;
    }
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
}

const PDF_SHA: &str = "d9664e2e48d5bcf47adc6b9468163f2d3dd3c85764ac92732f9e646e4ef57992";
const PDFIUM_SHA: &str = "8ce04d95762c702e1ca4ad22dc32cb3fbc196db80d77dfc9b5682059cb127eaa";
const RASTER_CAP: u64 = 8 * 1024 * 1024;

fn raster_inventory(root: &Path) -> BTreeMap<String, String> {
    fn visit(root: &Path, here: &Path, files: &mut BTreeMap<String, String>, total: &mut u64) {
        let m = fs::symlink_metadata(here).unwrap();
        assert!(m.is_dir() && m.file_attributes() & 0x400 == 0);
        for entry in fs::read_dir(here).unwrap() {
            let path = entry.unwrap().path();
            let m = fs::symlink_metadata(&path).unwrap();
            assert!(m.file_attributes() & 0x400 == 0);
            let name = path
                .strip_prefix(root)
                .unwrap()
                .to_str()
                .unwrap()
                .replace('\\', "/");
            assert!(
                name.len() <= 240
                    && name
                        .bytes()
                        .all(|c| c.is_ascii_alphanumeric() || b"/._+-".contains(&c))
            );
            if m.is_dir() {
                visit(root, &path, files, total);
            } else {
                let bytes = bounded(&path, 32 * 1024 * 1024);
                *total += bytes.len() as u64;
                assert!(*total <= 64 * 1024 * 1024 && files.len() < 256);
                assert!(files.insert(name, digest(&bytes)).is_none());
            }
        }
    }
    let mut files = BTreeMap::new();
    let mut total = 0;
    visit(root, root, &mut files, &mut total);
    files
}

fn raster_startup_stderr_ok(bytes: &[u8], executable: &Path) -> bool {
    if bytes.is_empty() {
        return true;
    }
    let Some(line) = std::str::from_utf8(bytes)
        .ok()
        .and_then(|s| s.strip_suffix("\r\n").or_else(|| s.strip_suffix('\n')))
    else {
        return false;
    };
    let Some(path) = line.strip_prefix("Failed to find real location of ") else {
        return false;
    };
    let Some(expected) = executable.to_str() else {
        return false;
    };
    let path = path.strip_prefix(r"\\?\").unwrap_or(path);
    let expected = expected.strip_prefix(r"\\?\").unwrap_or(expected);
    !path.chars().any(char::is_control) && path.eq_ignore_ascii_case(expected)
}

#[test]
#[ignore = "explicit pinned synthetic Windows PDF raster and separate OCR custody"]
fn fixed_pdf_raster_native_custody() {
    assert_eq!(required("NOVA10_OCR_NATIVE_QA"), "fixed-raster-only");
    let parent = PathBuf::from(required("NOVA10_OCR_QA_RASTER_ROOT"));
    assert!(parent.is_absolute());
    let png = run_native_raster(&parent, None).expect("QA_RASTER_RESULT");
    // The successful independent OCR proof remains mandatory. A second
    // native render must reach its release gate, then be terminated before
    // publishing any image bytes or launching another OCR worker.
    run_native_ocr(&png, false);
    assert!(run_native_raster(&parent, Some(&digest(&png))).is_none());
    println!("QA_OCR_NATIVE_FIXED_RASTER_CANCEL_PASS");
    println!("QA_OCR_NATIVE_FIXED_RASTER_CHAIN_PASS");
}

fn run_native_raster(parent: &Path, cancel_sha: Option<&str>) -> Option<Vec<u8>> {
    let root = parent.join("runtime");
    let input_path = parent.join("fixture.pdf");
    let data = bounded(&input_path, 4 * 1024 * 1024);
    assert_eq!(digest(&data), PDF_SHA);
    assert_eq!(data.len(), 18024);
    let manifest = bounded(&parent.join("inventory.tsv"), 64 * 1024);
    assert_eq!(
        digest(&manifest),
        required("NOVA10_OCR_QA_RASTER_INVENTORY_SHA")
    );
    let expected: BTreeMap<_, _> = std::str::from_utf8(&manifest)
        .unwrap()
        .lines()
        .map(|line| {
            let (sha, name) = line.split_once('\t').unwrap();
            (name.to_owned(), sha.to_owned())
        })
        .collect();
    assert_eq!(raster_inventory(&root), expected);
    assert_eq!(
        expected.get("pypdfium2_raw/pdfium.dll").map(String::as_str),
        Some(PDFIUM_SHA)
    );

    let mut nonce = [0u8; 16];
    getrandom::fill(&mut nonce).unwrap();
    let name = format!("Nova10.RasterQA.{:032x}", u128::from_be_bytes(nonce));
    let profile = AppContainerProfile::create_or_open(&name, &name, &name).unwrap();
    assert!(profile.was_created());
    let mut guard = Profile(Some(profile));
    let profile = guard.0.as_ref().unwrap();
    let sid = profile.sid_string().unwrap();
    let owner = current_user_sid_string().unwrap();
    assert!(sid.starts_with("S-1-15-2-") && owner.starts_with("S-1-"));
    SecurityDescriptor::from_sddl(&format!("D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{owner})"))
        .unwrap()
        .apply_to_tree(parent, true)
        .unwrap();
    SecurityDescriptor::from_sddl(&format!(
        "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{owner})(A;OICI;GRGX;;;{sid})"
    ))
    .unwrap()
    .apply_to_tree(&root, true)
    .unwrap();
    assert_eq!(raster_inventory(&root), expected);

    let (input, writer) = if cancel_sha.is_some() {
        let (read, write) = anonymous_pipe().unwrap();
        (File::from(read), Some(File::from(write)))
    } else {
        (File::open(&input_path).unwrap(), None)
    };
    let stdout = parent.join(if cancel_sha.is_some() {
        "cancel-ready"
    } else {
        "raster.png"
    });
    let stderr = parent.join(if cancel_sha.is_some() {
        "cancel-stderr"
    } else {
        "stderr"
    });
    let output = File::create_new(&stdout).unwrap();
    let error = File::create_new(&stderr).unwrap();
    let limits = JobLimits::new()
        .kill_on_close(true)
        .active_processes(1)
        .process_memory(256 * 1024 * 1024);
    let job = Job::create(&limits).unwrap();
    assert_eq!(job.limits().unwrap(), limits);
    let exe = root.join("python.exe");
    let mut launch = Launch::new(&exe);
    launch.arg("-I").arg("-B").arg("fixed_raster_guest.py");
    if cancel_sha.is_some() {
        launch.arg("--fixed-result-gate-qa");
    }
    launch
        .app_container(profile)
        .current_dir(&root)
        .env_clear()
        .env("SystemRoot", required("SystemRoot"))
        .env("LOCALAPPDATA", required("LOCALAPPDATA"))
        .stdin(&input)
        .stdout(&output)
        .stderr(&error);
    let suspended = launch
        .spawn_suspended_in_job(&job)
        .expect("QA_RASTER_SUSPENDED_CREATION");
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
        fs::canonicalize(&exe).unwrap()
    );
    assert!(launch.spawn_suspended_in_job(&job).is_err());
    let process = suspended.resume().unwrap();
    // Drop all host read-end copies so terminating the child releases a
    // blocked writer. Only a bounded fixed fixture is ever written.
    drop(launch);
    drop(input);
    let writer = writer.map(|mut pipe| {
        std::thread::spawn(move || {
            pipe.write_all(&data).unwrap();
            pipe.flush().unwrap();
            pipe
        })
    });
    let deadline = Instant::now() + Duration::from_secs(25);
    let ready = cancel_sha.map(|sha| format!("QA_RASTER_RESULT_READY sha={sha}\n").into_bytes());
    loop {
        if Instant::now() >= deadline
            || fs::metadata(&stdout).unwrap().len()
                > ready.as_ref().map_or(RASTER_CAP, |r| r.len() as u64)
            || fs::metadata(&stderr).unwrap().len() > STDERR_LIMIT
        {
            job.terminate(78).unwrap();
            assert_eq!(
                process.wait(Some(Duration::from_secs(5))).unwrap(),
                WaitOutcome::Signaled
            );
            if let Some(writer) = writer {
                let _ = writer.join();
            }
            panic!("QA_RASTER_DEADLINE_OR_OUTPUT_LIMIT");
        }
        if let Some(ref ready) = ready {
            if fs::metadata(&stdout).unwrap().len() == ready.len() as u64 {
                assert_eq!(bounded(&stdout, 256), *ready);
                assert_eq!(
                    process.wait(Some(Duration::from_millis(100))).unwrap(),
                    WaitOutcome::TimedOut,
                    "QA_RASTER_GATE_CHILD_NOT_ACTIVE"
                );
                job.terminate(79).unwrap();
                assert_eq!(
                    process.wait(Some(Duration::from_secs(5))).unwrap(),
                    WaitOutcome::Signaled
                );
                break;
            }
        }
        match process.wait(Some(Duration::from_millis(20))).unwrap() {
            WaitOutcome::Signaled => {
                assert!(cancel_sha.is_none(), "QA_RASTER_GATE_EARLY_EXIT");
                break;
            }
            WaitOutcome::TimedOut => {}
            WaitOutcome::Abandoned => panic!("QA_RASTER_WAIT_ABANDONED"),
        }
    }
    let exit = process.exit_code().unwrap();
    assert_eq!(job.limits().unwrap(), limits);
    drop(process);
    drop(job);
    drop(output);
    drop(error);
    if let Some(writer) = writer {
        drop(writer.join().unwrap());
    }
    guard.0.take().unwrap().delete().unwrap();
    assert_eq!(raster_inventory(&root), expected);
    assert_eq!(digest(&bounded(&input_path, 4 * 1024 * 1024)), PDF_SHA);
    let diagnostic = bounded(&stderr, STDERR_LIMIT);
    assert!(
        raster_startup_stderr_ok(&diagnostic, &exe),
        "QA_RASTER_STDERR bytes={} sha256={}",
        diagnostic.len(),
        digest(&diagnostic)
    );
    if let Some(ready) = ready {
        assert_eq!(exit, Some(79));
        assert_eq!(bounded(&stdout, 256), ready);
        // Only the digest was disclosed, not PNG bytes. No OCR invocation.
        fs::remove_file(&stdout).unwrap();
        fs::remove_file(&stderr).unwrap();
        return None;
    }
    assert_eq!(exit, Some(0), "QA_RASTER_CHILD_EXIT");
    let png = bounded(&stdout, RASTER_CAP);
    // Only the fixed synthetic 2000x850 RGB PNG can enter the second QA stage.
    assert!(png.len() > 33 && &png[..16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR");
    assert_eq!(u32::from_be_bytes(png[16..20].try_into().unwrap()), 2000);
    assert_eq!(u32::from_be_bytes(png[20..24].try_into().unwrap()), 850);
    assert_eq!(&png[24..29], &[8, 2, 0, 0, 0]);
    Some(png)
}

// Separate selected-page fixed native candidate; old fixed guest/archive
// and existing default custody tests remain unchanged.
#[cfg(feature = "ocr-native-qa")]
#[path = "fixtures/ocr_selected_raster.rs"]
mod ocr_selected_raster;
