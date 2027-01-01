// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/ocr_native/raster/windows.rs
// Amac: Secilen taranmis PDF sayfasinin kapali native byte host'u.
// Modul - Rust | BURAK DEV STANDARD
// Version: 0.1.0
// Aciklama: Pinned renderer, fresh private stage, fixed framed input/output.
// Bagimli Oldugu Katman: Native Runtime | win-custody
use super::{read, verify_output, verify_ready, RasterSelection, VerifiedRasterRuntime, E, HEADER};
use std::{
    fs::{self, File},
    io::Write,
    path::{Path, PathBuf},
    sync::atomic::{AtomicBool, Ordering},
    thread,
    time::{Duration, Instant},
};
use win_custody::{
    anonymous_pipe, current_user_sid_string, AppContainerProfile, Job, JobLimits, Launch,
    SecurityDescriptor, WaitOutcome,
};
const STDERR_LIMIT: u64 = 4096;
const DEADLINE: Duration = Duration::from_secs(25);

struct Stage {
    parent: PathBuf,
    root: PathBuf,
}
impl Drop for Stage {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.parent);
    }
}
fn nonce() -> Result<String, E> {
    let mut data = [0u8; 16];
    getrandom::fill(&mut data).map_err(|_| E::Stage)?;
    Ok(format!("{:032x}", u128::from_be_bytes(data)))
}
fn host_sid() -> Result<String, E> {
    let sid = current_user_sid_string().map_err(|_| E::Boundary)?;
    if !sid.starts_with("S-1-") {
        return Err(E::Boundary);
    }
    Ok(sid)
}
impl Stage {
    fn new(runtime: &VerifiedRasterRuntime) -> Result<Self, E> {
        let parent = fs::canonicalize(std::env::temp_dir())
            .map_err(|_| E::Stage)?
            .join(format!("nova10-selected-raster-{}", nonce()?));
        fs::create_dir(&parent).map_err(|_| E::Stage)?;
        let stage = Self {
            root: parent.join("runtime"),
            parent,
        };
        let host = host_sid()?;
        SecurityDescriptor::from_sddl(&format!("D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{host})"))
            .map_err(|_| E::Boundary)?
            .apply_to_tree(&stage.parent, true)
            .map_err(|_| E::Boundary)?;
        fs::create_dir(&stage.root).map_err(|_| E::Stage)?;
        for (name, data) in &runtime.files {
            let path = stage.root.join(name);
            fs::create_dir_all(path.parent().ok_or(E::Stage)?).map_err(|_| E::Stage)?;
            File::create_new(path)
                .and_then(|mut f| f.write_all(data))
                .map_err(|_| E::Stage)?;
        }
        stage.check(runtime)?;
        Ok(stage)
    }
    fn check(&self, runtime: &VerifiedRasterRuntime) -> Result<(), E> {
        let actual = VerifiedRasterRuntime::verify(&self.root)?;
        if actual.files != runtime.files {
            return Err(E::Integrity);
        }
        Ok(())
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
#[derive(Debug)]
pub struct NativeRasterResult {
    pub header: Vec<u8>,
    pub png: Vec<u8>,
}
fn cancelled(flag: &AtomicBool) -> bool {
    flag.load(Ordering::Acquire)
}
fn size(path: &Path) -> Result<u64, E> {
    Ok(fs::metadata(path).map_err(|_| E::Stage)?.len())
}
fn stderr_ok(bytes: &[u8], exe: &Path) -> bool {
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
    let Some(expected) = exe.to_str() else {
        return false;
    };
    let path = path.strip_prefix(r"\\?\").unwrap_or(path);
    let expected = expected.strip_prefix(r"\\?\").unwrap_or(expected);
    !path.chars().any(char::is_control) && path.eq_ignore_ascii_case(expected)
}

fn run(
    stage: &Stage,
    runtime: &VerifiedRasterRuntime,
    selection: &RasterSelection,
    request: Vec<u8>,
    flag: &AtomicBool,
) -> Result<NativeRasterResult, E> {
    let name = format!("Nova10.SelectedRaster.{}", nonce()?);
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
    SecurityDescriptor::from_sddl(&format!(
        "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{host})(A;OICI;GRGX;;;{sid})"
    ))
    .map_err(|_| E::Boundary)?
    .apply_to_tree(&stage.root, true)
    .map_err(|_| E::Boundary)?;
    stage.check(runtime)?;
    let (read_pipe, write_pipe) = anonymous_pipe().map_err(|_| E::Boundary)?;
    let input = File::from(read_pipe);
    let mut writer = File::from(write_pipe);
    let stdout = stage.parent.join("stdout");
    let stderr = stage.parent.join("stderr");
    let output = File::create_new(&stdout).map_err(|_| E::Stage)?;
    let error = File::create_new(&stderr).map_err(|_| E::Stage)?;
    let limits = JobLimits::new()
        .kill_on_close(true)
        .active_processes(1)
        .process_memory(256 * 1024 * 1024);
    let job = Job::create(&limits).map_err(|_| E::Boundary)?;
    if job.limits().map_err(|_| E::Boundary)? != limits {
        return Err(E::Boundary);
    }
    let exe = stage.root.join("python.exe");
    let mut launch = Launch::new(&exe);
    launch
        .arg("-I")
        .arg("-B")
        .arg("selected_raster_guest.py")
        .app_container(profile)
        .current_dir(&stage.root)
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
    if cancelled(flag) {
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
        || fs::canonicalize(suspended.process().image_path().map_err(|_| E::Boundary)?)
            .map_err(|_| E::Boundary)?
            != fs::canonicalize(&exe).map_err(|_| E::Boundary)?
    {
        return Err(E::Boundary);
    }
    for cap in [
        "internetClient",
        "internetClientServer",
        "privateNetworkClientServer",
    ] {
        if suspended
            .process()
            .has_capability(cap)
            .map_err(|_| E::Boundary)?
        {
            return Err(E::Boundary);
        }
    }
    if cancelled(flag) {
        return Err(E::Cancelled);
    }
    let process = suspended.resume().map_err(|_| E::Boundary)?;
    drop(launch);
    drop(input);
    let mut pending = Some(thread::spawn(move || {
        writer
            .write_all(&request)
            .and_then(|_| writer.flush())
            .map_err(|_| E::Frame)?;
        Ok::<File, E>(writer)
    }));
    let deadline = Instant::now() + DEADLINE;
    let mut header = None;
    let mut cap = HEADER as u64;
    let terminal = (|| -> Result<(), E> {
        loop {
            if cancelled(flag) {
                return Err(E::Cancelled);
            }
            if Instant::now() >= deadline {
                return Err(E::Deadline);
            }
            let n = size(&stdout)?;
            if n > cap || size(&stderr)? > STDERR_LIMIT {
                return Err(E::Limit);
            }
            if header.is_none() && n == HEADER as u64 {
                let candidate = read(&stdout, HEADER as u64)?;
                let ready = verify_ready(selection, &candidate)?;
                // Complete request was consumed before READY. Still wait for
                // a bounded writer completion rather than blocking on join.
                if pending.as_ref().is_some_and(|w| w.is_finished()) {
                    let mut pipe = pending
                        .take()
                        .ok_or(E::Frame)?
                        .join()
                        .map_err(|_| E::Frame)??;
                    if cancelled(flag) {
                        return Err(E::Cancelled);
                    }
                    cap = (HEADER + ready.size) as u64;
                    pipe.write_all(b"G")
                        .and_then(|_| pipe.flush())
                        .map_err(|_| E::Frame)?;
                    drop(pipe);
                    header = Some(candidate);
                }
            }
            match process
                .wait(Some(Duration::from_millis(20)))
                .map_err(|_| E::Boundary)?
            {
                WaitOutcome::Signaled => {
                    return match process.exit_code().map_err(|_| E::Boundary)? {
                        Some(0) if header.is_some() => Ok(()),
                        Some(64) => Err(E::Rejected),
                        _ => Err(E::Frame),
                    }
                }
                WaitOutcome::TimedOut => {}
                WaitOutcome::Abandoned => return Err(E::Boundary),
            }
        }
    })();
    // No early return while a writer holds source bytes. Terminate the
    // owned job first, close the child's handle, then collect the writer.
    let cleanup = (|| -> Result<(), E> {
        if terminal.is_err() {
            job.terminate(if terminal == Err(E::Cancelled) {
                79
            } else {
                78
            })
            .map_err(|_| E::Cleanup)?;
            if process
                .wait(Some(Duration::from_secs(5)))
                .map_err(|_| E::Cleanup)?
                != WaitOutcome::Signaled
            {
                return Err(E::Cleanup);
            }
        }
        if job.limits().map_err(|_| E::Boundary)? != limits {
            return Err(E::Boundary);
        }
        Ok(())
    })();
    drop(process);
    drop(job);
    drop(output);
    drop(error);
    if let Some(w) = pending.take() {
        let end = Instant::now() + Duration::from_secs(5);
        while !w.is_finished() && Instant::now() < end {
            thread::sleep(Duration::from_millis(10));
        }
        if !w.is_finished() {
            return Err(E::Cleanup);
        }
        let _ = w.join();
    }
    guard
        .0
        .take()
        .ok_or(E::Cleanup)?
        .delete()
        .map_err(|_| E::Cleanup)?;
    cleanup?;
    stage.check(runtime)?;
    terminal?;
    if cancelled(flag) {
        return Err(E::Cancelled);
    }
    if !stderr_ok(&read(&stderr, STDERR_LIMIT)?, &exe) {
        return Err(E::Frame);
    }
    let raw = read(&stdout, cap)?;
    let head = header.ok_or(E::Frame)?;
    if raw.get(..HEADER) != Some(head.as_slice()) {
        return Err(E::Frame);
    }
    let png = raw[HEADER..].to_vec();
    verify_output(&verify_ready(selection, &head)?, &png)?;
    Ok(NativeRasterResult { header: head, png })
}

/// Fixed selected-page rendering only. Caller must authorize exact source
/// before calling and re-check authority before publishing the result.
// @dev-id NOVA10-OCR-SELECTED-NATIVE-001
// @purpose Keep the selected scan source and derived image inside bounded native custody.
// @contract No caller paths or command; cancellation rejects the entire result.
pub fn rasterize_windows(
    runtime: &VerifiedRasterRuntime,
    source: &[u8],
    selection: &RasterSelection,
    flag: &AtomicBool,
) -> Result<NativeRasterResult, E> {
    if cancelled(flag) {
        return Err(E::Cancelled);
    }
    let request = selection.request(source)?;
    let stage = Stage::new(runtime)?;
    let result = run(&stage, runtime, selection, request, flag);
    fs::remove_dir_all(&stage.parent).map_err(|_| E::Cleanup)?;
    if cancelled(flag) {
        return Err(E::Cancelled);
    }
    result
}
