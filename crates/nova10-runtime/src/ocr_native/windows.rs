// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/ocr_native/windows.rs
// Amac: Secili normalize PNG byte custody, yerel OCR motoru ve sonuc siniri.
// Modul - Rust | BURAK DEV STANDARD
// Version: 0.1.0
// Aciklama: Pinli byte custody adayi; urun yetkisi yok.
// Bagimli Oldugu Katman: Native Runtime | QA
//! Candidate, no user route or permission grant. Windows process custody
//! follows the existing PDF host: private fresh stage, read/execute-only
//! AppContainer, one-process Job, fixed stdin/stdout and no caller paths.

use super::{
    validate_text, verify_png, NativeOcrResult, OcrError as E, VerifiedOcrRuntime, MAX_SOURCE,
    MAX_TEXT,
};
use std::{
    fs::{self, File},
    io::{Read, Write},
    os::windows::fs::MetadataExt,
    path::{Path, PathBuf},
    sync::atomic::{AtomicBool, Ordering},
    time::{Duration, Instant},
};
use win_custody::{
    current_user_sid_string, AppContainerProfile, Job, JobLimits, Launch, SecurityDescriptor,
    WaitOutcome,
};
const STDERR_LIMIT: u64 = 4096;
const TIME_LIMIT: Duration = Duration::from_secs(25);

fn payload(runtime: &VerifiedOcrRuntime) -> [(&str, &[u8]); 3] {
    [
        ("tesseract.exe", &runtime.engine),
        ("eng.traineddata", &runtime.eng),
        ("tur.traineddata", &runtime.tur),
    ]
}

fn read_bounded(path: &Path, cap: u64) -> Result<Vec<u8>, E> {
    let meta = fs::symlink_metadata(path).map_err(|_| E::Stage)?;
    if !meta.is_file() || meta.file_attributes() & 0x400 != 0 {
        return Err(E::Integrity);
    }
    if meta.len() > cap {
        return Err(E::Limit);
    }
    let file = File::open(path).map_err(|_| E::Stage)?;
    let opened = file.metadata().map_err(|_| E::Stage)?;
    if !opened.is_file() || opened.file_attributes() & 0x400 != 0 || opened.len() != meta.len() {
        return Err(E::Integrity);
    }
    let mut result = Vec::new();
    file.take(cap + 1)
        .read_to_end(&mut result)
        .map_err(|_| E::Stage)?;
    if result.len() as u64 != meta.len() || result.len() as u64 > cap {
        return Err(E::Integrity);
    }
    Ok(result)
}

struct Stage {
    parent: PathBuf,
    runtime: PathBuf,
}

impl Drop for Stage {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.parent);
    }
}

fn write_new(path: &Path, bytes: &[u8]) -> Result<(), E> {
    File::create_new(path)
        .and_then(|mut file| file.write_all(bytes))
        .map_err(|_| E::Stage)
}

fn host_sid() -> Result<String, E> {
    let host = current_user_sid_string().map_err(|_| E::Boundary)?;
    if !host.starts_with("S-1-") {
        return Err(E::Boundary);
    }
    Ok(host)
}

impl Stage {
    fn new(runtime: &VerifiedOcrRuntime, data: &[u8]) -> Result<Self, E> {
        let mut nonce = [0u8; 16];
        getrandom::fill(&mut nonce).map_err(|_| E::Stage)?;
        let base = fs::canonicalize(std::env::temp_dir()).map_err(|_| E::Stage)?;
        let parent = base.join(format!(
            "nova10-ocr-host-{:032x}",
            u128::from_be_bytes(nonce)
        ));
        fs::create_dir(&parent).map_err(|_| E::Stage)?;
        let bundle = Self {
            runtime: parent.join("runtime"),
            parent,
        };
        // No user document bytes are staged until the fresh parent is
        // protected for host and SYSTEM only.
        let host = host_sid()?;
        let acl =
            SecurityDescriptor::from_sddl(&format!("D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{host})"))
                .map_err(|_| E::Boundary)?;
        acl.apply_to_tree(&bundle.parent, true)
            .map_err(|_| E::Boundary)?;
        fs::create_dir(&bundle.runtime).map_err(|_| E::Stage)?;
        for (name, bytes) in payload(runtime) {
            write_new(&bundle.runtime.join(name), bytes)?;
        }
        write_new(&bundle.parent.join("input"), data)?;
        bundle.check(runtime, data)?;
        Ok(bundle)
    }

    fn check(&self, runtime: &VerifiedOcrRuntime, data: &[u8]) -> Result<(), E> {
        let actual = fs::read_dir(&self.runtime)
            .map_err(|_| E::Integrity)?
            .collect::<Result<Vec<_>, _>>()
            .map_err(|_| E::Integrity)?;
        if actual.len() != 3 {
            return Err(E::Integrity);
        }
        for (name, expected) in payload(runtime) {
            if read_bounded(&self.runtime.join(name), expected.len() as u64)? != expected {
                return Err(E::Integrity);
            }
        }
        if read_bounded(&self.parent.join("input"), MAX_SOURCE as u64)? != data {
            return Err(E::Integrity);
        }
        Ok(())
    }

    fn cleanup(&self) -> Result<(), E> {
        fs::remove_dir_all(&self.parent).map_err(|_| E::Cleanup)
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

fn cancelled(flag: &AtomicBool) -> bool {
    flag.load(Ordering::Acquire)
}

fn size_ok(output: &Path, error: &Path) -> bool {
    fs::metadata(output).is_ok_and(|m| m.len() <= MAX_TEXT as u64)
        && fs::metadata(error).is_ok_and(|m| m.len() <= STDERR_LIMIT)
}

fn run(
    stage: &Stage,
    runtime: &VerifiedOcrRuntime,
    data: &[u8],
    admitted_sha: &str,
    cancellation: &AtomicBool,
) -> Result<NativeOcrResult, E> {
    let mut nonce = [0u8; 16];
    getrandom::fill(&mut nonce).map_err(|_| E::Boundary)?;
    let name = format!("Nova10.OcrHost.{:032x}", u128::from_be_bytes(nonce));
    let profile =
        AppContainerProfile::create_or_open(&name, &name, &name).map_err(|_| E::Boundary)?;
    if !profile.was_created() {
        return Err(E::Boundary);
    }
    let mut guard = Profile(Some(profile));
    let profile = guard.0.as_ref().ok_or(E::Boundary)?;
    let sid = profile.sid_string().map_err(|_| E::Boundary)?;
    if !sid.starts_with("S-1-15-2-") {
        return Err(E::Boundary);
    }
    let host = host_sid()?;
    let readonly = SecurityDescriptor::from_sddl(&format!(
        "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{host})(A;OICI;GRGX;;;{sid})"
    ))
    .map_err(|_| E::Boundary)?;
    readonly
        .apply_to_tree(&stage.runtime, true)
        .map_err(|_| E::Boundary)?;
    stage.check(runtime, data)?;

    let input = File::open(stage.parent.join("input")).map_err(|_| E::Stage)?;
    let stdout_path = stage.parent.join("stdout");
    let stderr_path = stage.parent.join("stderr");
    let output = File::create_new(&stdout_path).map_err(|_| E::Stage)?;
    let error = File::create_new(&stderr_path).map_err(|_| E::Stage)?;
    let limits = JobLimits::new()
        .kill_on_close(true)
        .active_processes(1)
        .process_memory(256 * 1024 * 1024);
    let job = Job::create(&limits).map_err(|_| E::Boundary)?;
    if job.limits().map_err(|_| E::Boundary)? != limits {
        return Err(E::Boundary);
    }
    let exe = stage.runtime.join("tesseract.exe");
    let mut launch = Launch::new(&exe);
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
        .current_dir(&stage.runtime)
        .env_clear()
        .env(
            "SystemRoot",
            std::env::var("SystemRoot").map_err(|_| E::Boundary)?,
        )
        .env(
            "LOCALAPPDATA",
            std::env::var("LOCALAPPDATA").map_err(|_| E::Boundary)?,
        )
        .env("OMP_THREAD_LIMIT", "1")
        .stdin(&input)
        .stdout(&output)
        .stderr(&error);
    if cancelled(cancellation) {
        return Err(E::Cancelled);
    }
    let suspended = launch
        .spawn_suspended_in_job(&job)
        .map_err(|_| E::Boundary)?;
    if suspended
        .process()
        .wait(Some(Duration::ZERO))
        .map_err(|_| E::Boundary)?
        != WaitOutcome::TimedOut
        || !suspended
            .process()
            .is_app_container()
            .map_err(|_| E::Boundary)?
        || suspended
            .process()
            .has_capability("internetClient")
            .map_err(|_| E::Boundary)?
        || job.limits().map_err(|_| E::Boundary)? != limits
    {
        return Err(E::Boundary);
    }
    // Confirm the actual suspended primary image, not just the requested path.
    let observed_image = suspended.process().image_path().map_err(|_| E::Boundary)?;
    if fs::canonicalize(observed_image).map_err(|_| E::Boundary)?
        != fs::canonicalize(&exe).map_err(|_| E::Boundary)?
        || suspended
            .process()
            .has_capability("internetClientServer")
            .map_err(|_| E::Boundary)?
        || suspended
            .process()
            .has_capability("privateNetworkClientServer")
            .map_err(|_| E::Boundary)?
    {
        return Err(E::Boundary);
    }
    // Creation-time Job and zero-capability profile are established before
    // untrusted data is read. No user-selected command, paths or arguments.
    if cancelled(cancellation) {
        return Err(E::Cancelled);
    }
    let process = suspended.resume().map_err(|_| E::Boundary)?;
    let deadline = Instant::now() + TIME_LIMIT;
    let terminal = loop {
        let reason = if cancelled(cancellation) {
            Some(E::Cancelled)
        } else if !size_ok(&stdout_path, &stderr_path) {
            Some(E::Limit)
        } else if Instant::now() >= deadline {
            Some(E::Deadline)
        } else {
            None
        };
        if let Some(reason) = reason {
            job.terminate(if reason == E::Cancelled { 79 } else { 78 })
                .map_err(|_| E::Cleanup)?;
            if process
                .wait(Some(Duration::from_secs(5)))
                .map_err(|_| E::Cleanup)?
                != WaitOutcome::Signaled
            {
                return Err(E::Cleanup);
            }
            break Err(reason);
        }
        match process
            .wait(Some(Duration::from_millis(20)))
            .map_err(|_| E::Boundary)?
        {
            WaitOutcome::Signaled => {
                break match process.exit_code().map_err(|_| E::Boundary)? {
                    Some(0) => Ok(()),
                    Some(2) => Err(E::Rejected),
                    _ => Err(E::Boundary),
                }
            }
            WaitOutcome::TimedOut => {}
            WaitOutcome::Abandoned => return Err(E::Boundary),
        }
    };
    if job.limits().map_err(|_| E::Boundary)? != limits || !size_ok(&stdout_path, &stderr_path) {
        return Err(E::Limit);
    }
    drop(process);
    drop(launch);
    drop(job);
    drop(output);
    drop(error);
    drop(input);
    guard
        .0
        .take()
        .ok_or(E::Cleanup)?
        .delete()
        .map_err(|_| E::Cleanup)?;
    stage.check(runtime, data)?;
    terminal?;
    let stderr = read_bounded(&stderr_path, STDERR_LIMIT)?;
    if !stderr.is_empty() {
        return Err(E::Frame);
    }
    if cancelled(cancellation) {
        return Err(E::Cancelled);
    }
    let raw = read_bounded(&stdout_path, MAX_TEXT as u64)?;
    let text = validate_text(&raw)?;
    Ok(NativeOcrResult {
        source: verify_png(data, admitted_sha)?,
        engine_sha256: runtime.engine_sha256().to_owned(),
        text,
    })
}

/// Execute only the pinned OCR host against caller-owned admitted PNG bytes.
/// No admission route is wired in this candidate. The caller must still
/// enforce trusted authorization before reading bytes or invoking this host.
// @dev-id NOVA10-OCR-NATIVE-HOST-001
// @purpose Own the native process and protect selected bytes/result custody.
// @contract No product admission; withhold all results on cancellation or custody failure.
pub fn recognize_windows(
    runtime: &VerifiedOcrRuntime,
    data: &[u8],
    admitted_sha: &str,
    cancellation: &AtomicBool,
) -> Result<NativeOcrResult, E> {
    verify_png(data, admitted_sha)?;
    if cancelled(cancellation) {
        return Err(E::Cancelled);
    }
    let stage = Stage::new(runtime, data)?;
    let result = run(&stage, runtime, data, admitted_sha, cancellation);
    stage.cleanup()?;
    if cancelled(cancellation) {
        return Err(E::Cancelled);
    }
    result
}
