// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/pdf_native/windows.rs
// Amac: Sabit PDF reader icin Windows AppContainer, Job ve secili byte custody.
// Modul - Rust | BURAK DEV STANDARD
use super::{digest, flat_files, read_bounded, PdfNativeError as E, VerifiedPdfRuntime};
use std::{
    fs::{self, File},
    io::Write,
    path::{Path, PathBuf},
    sync::atomic::{AtomicBool, Ordering},
    time::{Duration, Instant},
};
use win_custody::{
    current_user_sid_string, AppContainerProfile, Job, JobLimits, Launch, SecurityDescriptor,
    WaitOutcome,
};

const PDF_LIMIT: usize = 16 * 1024 * 1024;
const FRAME_LIMIT: u64 = 4 * 1024 * 1024;
const STDERR_LIMIT: u64 = 4096;
const TIME_LIMIT: Duration = Duration::from_secs(25);

/// Data-only response. The composing service must still validate the entire
/// strict receipt against the admitted exact source bytes, current session,
/// collection and cancellation state before any repository write.
pub struct NativePdfResult {
    pub source_sha256: String,
    pub frame: Vec<u8>,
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
    fn new(runtime: &VerifiedPdfRuntime, data: &[u8]) -> Result<Self, E> {
        let mut nonce = [0u8; 16];
        getrandom::fill(&mut nonce).map_err(|_| E::Stage)?;
        let base = fs::canonicalize(std::env::temp_dir()).map_err(|_| E::Stage)?;
        let parent = base.join(format!("nova10-pdf-{:032x}", u128::from_be_bytes(nonce)));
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
        for (name, bytes) in &runtime.files {
            write_new(&bundle.runtime.join(name), bytes)?;
        }
        write_new(&bundle.parent.join("input"), data)?;
        bundle.check(runtime, data)?;
        Ok(bundle)
    }

    fn check(&self, runtime: &VerifiedPdfRuntime, data: &[u8]) -> Result<(), E> {
        let actual = flat_files(&self.runtime, runtime.files.len())?;
        if !actual.keys().eq(runtime.files.keys()) {
            return Err(E::Integrity);
        }
        for (name, path) in actual {
            let expected = &runtime.files[&name];
            if read_bounded(&path, expected.len() as u64)? != *expected {
                return Err(E::Integrity);
            }
        }
        if read_bounded(&self.parent.join("input"), PDF_LIMIT as u64)? != data {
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
    fs::metadata(output).is_ok_and(|m| m.len() <= FRAME_LIMIT)
        && fs::metadata(error).is_ok_and(|m| m.len() <= STDERR_LIMIT)
}

// Same exact CPython v3.14.11 getpath warning contract proved by the fixed
// native QA. No arbitrary stderr is silently discarded.
fn stderr_ok(bytes: &[u8], executable: &Path) -> bool {
    if bytes.is_empty() {
        return true;
    }
    let Ok(message) = std::str::from_utf8(bytes) else {
        return false;
    };
    let Some(line) = message
        .strip_suffix("\r\n")
        .or_else(|| message.strip_suffix('\n'))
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

fn run(
    stage: &Stage,
    runtime: &VerifiedPdfRuntime,
    data: &[u8],
    cancellation: &AtomicBool,
) -> Result<NativePdfResult, E> {
    let mut nonce = [0u8; 16];
    getrandom::fill(&mut nonce).map_err(|_| E::Boundary)?;
    let name = format!("Nova10.Pdf.{:032x}", u128::from_be_bytes(nonce));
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
    let exe = stage.runtime.join("python.exe");
    let mut launch = Launch::new(&exe);
    launch
        .arg("-I")
        .arg("-B")
        .arg("pdf_text_worker.py")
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
            job.terminate(78).map_err(|_| E::Cleanup)?;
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
                    Some(2) => Err(E::ParserRejected),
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
    let stderr = read_bounded(&stderr_path, STDERR_LIMIT)?;
    if !stderr_ok(&stderr, &exe) {
        return Err(E::Frame);
    }
    terminal?;
    if cancelled(cancellation) {
        return Err(E::Cancelled);
    }
    let frame = read_bounded(&stdout_path, FRAME_LIMIT)?;
    if frame.is_empty() {
        return Err(E::Frame);
    }
    Ok(NativePdfResult {
        source_sha256: digest(data),
        frame,
    })
}

/// Execute only the pinned PDF worker against caller-owned admitted bytes.
/// No admission route is wired in this candidate. The caller must still
/// enforce trusted authorization before reading bytes or invoking this host.
pub fn extract_windows(
    runtime: &VerifiedPdfRuntime,
    data: &[u8],
    cancellation: &AtomicBool,
) -> Result<NativePdfResult, E> {
    if data.len() > PDF_LIMIT || !data.starts_with(b"%PDF-") {
        return Err(E::Source);
    }
    if cancelled(cancellation) {
        return Err(E::Cancelled);
    }
    let stage = Stage::new(runtime, data)?;
    let result = run(&stage, runtime, data, cancellation);
    stage.cleanup()?;
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_any_other_startup_stderr() {
        let exe = Path::new(r"C:\fixed\runtime\python.exe");
        assert!(stderr_ok(b"", exe));
        assert!(stderr_ok(
            b"Failed to find real location of C:\\fixed\\runtime\\python.exe\r\n",
            exe
        ));
        assert!(!stderr_ok(
            b"Failed to find real location of C:\\other\\runtime\\python.exe\r\n",
            exe
        ));
        assert!(!stderr_ok(
            b"Failed to find real location of C:\\fixed\\runtime\\python.exe\nextra\n",
            exe
        ));
    }
}
