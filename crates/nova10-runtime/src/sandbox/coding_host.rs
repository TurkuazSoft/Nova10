// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/sandbox/coding_host.rs
// Amac: Pinli WASI runtime icin Rust sahipliginde sabit native runner
// Modul - Rust | BURAK DEV STANDARD
//! Candidate runner. No shell, host path supplied by callers, network endpoint,
//! arbitrary executable or writable guest mapping. Product admission remains
//! disabled until a real authenticated owner route and package gate are wired.
use super::{
    coding_plan::{bind, ConfirmedRun, RunScope, SnapshotFile, DEADLINE_MS},
    coding_report::{parse_report, ExitKind},
    coding_runtime::{verify_stage, VerifiedRuntime},
};
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File, OpenOptions},
    io::{Read, Write},
    net::{Ipv4Addr, TcpListener, TcpStream},
    path::{Path, PathBuf},
    time::{Duration, Instant},
};

#[cfg(windows)]
const EXE: &str = "fixed-wasi-probe.exe";
#[cfg(target_os = "linux")]
const EXE: &str = "fixed-wasi-probe";
const MAX_FRAME: u64 = 4608;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum HostError {
    Binding,
    Confirmation,
    Stage,
    Boundary,
    Timeout,
    OutputLimit,
    NativeRejected,
    Report,
    Cleanup,
}

#[derive(Debug, PartialEq, Eq)]
pub struct HostReport {
    pub kind: ExitKind,
    pub fuel: u64,
    pub stdout: Vec<u8>,
    pub stderr: Vec<u8>,
}

struct Stage {
    parent: PathBuf,
    root: PathBuf,
}

impl Drop for Stage {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.parent);
    }
}

fn write_new(path: &Path, bytes: &[u8]) -> Result<(), HostError> {
    fs::create_dir_all(path.parent().ok_or(HostError::Stage)?).map_err(|_| HostError::Stage)?;
    let mut options = OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    options
        .open(path)
        .and_then(|mut file| file.write_all(bytes))
        .map_err(|_| HostError::Stage)
}

impl Stage {
    fn new(runtime: &VerifiedRuntime, source: &[u8]) -> Result<Self, HostError> {
        let mut random = [0; 16];
        getrandom::fill(&mut random).map_err(|_| HostError::Stage)?;
        let parent =
            std::env::temp_dir().join(format!("nova10-wasi-{:032x}", u128::from_be_bytes(random)));
        #[cfg(target_os = "linux")]
        {
            use std::os::unix::fs::DirBuilderExt;
            fs::DirBuilder::new()
                .mode(0o700)
                .create(&parent)
                .map_err(|_| HostError::Stage)?;
        }
        #[cfg(windows)]
        fs::create_dir(&parent).map_err(|_| HostError::Stage)?;
        let stage = Self {
            root: parent.join("guest"),
            parent,
        };
        #[cfg(windows)]
        {
            // Protect the fresh directory before adding source or runtime.
            use win_custody::{current_user_sid_string, SecurityDescriptor};
            let host = current_user_sid_string().map_err(|_| HostError::Boundary)?;
            let acl =
                SecurityDescriptor::from_sddl(&format!("D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{host})"))
                    .map_err(|_| HostError::Boundary)?;
            acl.apply_to_tree(&stage.parent, true)
                .map_err(|_| HostError::Boundary)?;
        }
        fs::create_dir(&stage.root).map_err(|_| HostError::Stage)?;
        for (name, data) in runtime.payload_files() {
            // Licenses remain in the portable installation, never mapped to guest.
            if !name.starts_with("licenses/") {
                write_new(&stage.root.join(name), data)?;
            }
        }
        write_new(&stage.root.join("fixture/input/source.py"), source)?;
        write_new(
            &stage.root.join("fixture/outside.txt"),
            b"synthetic host sentinel",
        )?;
        write_new(&stage.root.join("fixture/runtime/readonly.txt"), b"RO!!")?;
        #[cfg(target_os = "linux")]
        {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(stage.root.join(EXE), fs::Permissions::from_mode(0o700))
                .map_err(|_| HostError::Stage)?;
        }
        Ok(stage)
    }

    fn check_unchanged(&self, runtime: &VerifiedRuntime, source: &[u8]) -> Result<(), HostError> {
        // Check all paths and bytes, including the three synthetic controls.
        // Extra entries, reparse points, modified bytes and removed payloads
        // fail the exact check; guest files are never copied back.
        let mut expected = runtime
            .payload_files()
            .filter(|(name, _)| !name.starts_with("licenses/"))
            .collect::<std::collections::BTreeMap<_, _>>();
        expected.insert("fixture/input/source.py", source);
        expected.insert("fixture/outside.txt", b"synthetic host sentinel");
        expected.insert("fixture/runtime/readonly.txt", b"RO!!");
        verify_stage(&self.root, &expected).map_err(|_| HostError::Stage)
    }

    fn cleanup(self) -> Result<(), HostError> {
        fs::remove_dir_all(&self.parent).map_err(|_| HostError::Cleanup)
    }
}

fn listener() -> Result<TcpListener, HostError> {
    // An empty synthetic listener proves host loopback availability, not a
    // user service. It remains alive during the child's native denial check.
    let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).map_err(|_| HostError::Boundary)?;
    let addr = listener.local_addr().map_err(|_| HostError::Boundary)?;
    let mut client = TcpStream::connect_timeout(&addr, Duration::from_secs(2))
        .map_err(|_| HostError::Boundary)?;
    listener
        .set_nonblocking(true)
        .map_err(|_| HostError::Boundary)?;
    let deadline = Instant::now() + Duration::from_secs(2);
    let mut server = loop {
        match listener.accept() {
            Ok((server, _)) => break server,
            Err(e) if e.kind() == std::io::ErrorKind::WouldBlock && Instant::now() < deadline => {
                std::thread::sleep(Duration::from_millis(10));
            }
            Err(_) => return Err(HostError::Boundary),
        }
    };
    client
        .write_all(b"POSITIVE")
        .map_err(|_| HostError::Boundary)?;
    server
        .set_nonblocking(false)
        .map_err(|_| HostError::Boundary)?;
    server
        .set_read_timeout(Some(Duration::from_secs(2)))
        .map_err(|_| HostError::Boundary)?;
    let mut data = [0; 8];
    server
        .read_exact(&mut data)
        .map_err(|_| HostError::Boundary)?;
    if &data != b"POSITIVE" {
        return Err(HostError::Boundary);
    }
    Ok(listener)
}

fn size_ok(stdout: &Path, stderr: &Path) -> bool {
    [stdout, stderr]
        .iter()
        .all(|p| fs::metadata(p).is_ok_and(|m| m.len() <= MAX_FRAME))
}

fn read_output(path: &Path) -> Result<Vec<u8>, HostError> {
    let mut data = Vec::new();
    File::open(path)
        .map_err(|_| HostError::Report)?
        .take(MAX_FRAME + 1)
        .read_to_end(&mut data)
        .map_err(|_| HostError::Report)?;
    if data.len() as u64 > MAX_FRAME {
        return Err(HostError::OutputLimit);
    }
    Ok(data)
}

#[cfg(windows)]
fn native_run(
    stage: &Stage,
    port: u16,
    hash: &str,
    stdout: &Path,
    stderr: &Path,
) -> Result<(), HostError> {
    use win_custody::{
        current_user_sid_string, AppContainerProfile, Job, JobLimits, Launch, SecurityDescriptor,
        WaitOutcome,
    };

    struct Profile(Option<AppContainerProfile>);
    impl Drop for Profile {
        fn drop(&mut self) {
            if let Some(p) = self.0.take() {
                let _ = p.delete();
            }
        }
    }
    let mut random = [0; 16];
    getrandom::fill(&mut random).map_err(|_| HostError::Boundary)?;
    let name = format!("Nova10.Coding.{:032x}", u128::from_be_bytes(random));
    let profile = AppContainerProfile::create_or_open(&name, &name, &name)
        .map_err(|_| HostError::Boundary)?;
    if !profile.was_created() {
        return Err(HostError::Boundary);
    }
    let mut guard = Profile(Some(profile));
    let profile = guard.0.as_ref().ok_or(HostError::Boundary)?;
    let sid = profile.sid_string().map_err(|_| HostError::Boundary)?;
    let host = current_user_sid_string().map_err(|_| HostError::Boundary)?;
    if !sid.starts_with("S-1-15-2-") || !host.starts_with("S-1-") {
        return Err(HostError::Boundary);
    }
    let readonly = SecurityDescriptor::from_sddl(&format!(
        "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{host})(A;OICI;GRGX;;;{sid})"
    ))
    .map_err(|_| HostError::Boundary)?;
    readonly
        .apply_to_tree(&stage.root, true)
        .map_err(|_| HostError::Boundary)?;
    let denied = SecurityDescriptor::from_sddl(&format!("D:P(A;;FA;;;SY)(A;;FA;;;{host})"))
        .map_err(|_| HostError::Boundary)?;
    denied
        .apply_to_tree(&stage.root.join("fixture/outside.txt"), true)
        .map_err(|_| HostError::Boundary)?;

    let stdin_path = stage.parent.join("stdin");
    File::create_new(&stdin_path).map_err(|_| HostError::Stage)?;
    let input = File::open(stdin_path).map_err(|_| HostError::Stage)?;
    let output = File::create_new(stdout).map_err(|_| HostError::Stage)?;
    let error = File::create_new(stderr).map_err(|_| HostError::Stage)?;
    let limits = JobLimits::new()
        .kill_on_close(true)
        .active_processes(1)
        .process_memory(512 * 1024 * 1024);
    let job = Job::create(&limits).map_err(|_| HostError::Boundary)?;
    if job.limits().map_err(|_| HostError::Boundary)? != limits {
        return Err(HostError::Boundary);
    }
    let mut launch = Launch::new(stage.root.join(EXE));
    launch
        .arg(port.to_string())
        .arg(hash)
        .app_container(profile)
        .current_dir(&stage.root)
        .env_clear()
        .env(
            "SystemRoot",
            std::env::var("SystemRoot").map_err(|_| HostError::Boundary)?,
        )
        .env(
            "LOCALAPPDATA",
            std::env::var("LOCALAPPDATA").map_err(|_| HostError::Boundary)?,
        )
        .env("NOVA10_QA_EXPECTED_APP_SID", &sid)
        .stdin(&input)
        .stdout(&output)
        .stderr(&error);
    let suspended = launch
        .spawn_suspended_in_job(&job)
        .map_err(|_| HostError::Boundary)?;
    if suspended
        .process()
        .wait(Some(Duration::ZERO))
        .map_err(|_| HostError::Boundary)?
        != WaitOutcome::TimedOut
        || !suspended
            .process()
            .is_app_container()
            .map_err(|_| HostError::Boundary)?
        || suspended
            .process()
            .has_capability("internetClient")
            .map_err(|_| HostError::Boundary)?
        || job.limits().map_err(|_| HostError::Boundary)? != limits
    {
        return Err(HostError::Boundary);
    }
    // The pinned C adapter verifies exact primary-token SID, empty caps and
    // job membership before any guest instruction executes.
    let process = suspended.resume().map_err(|_| HostError::Boundary)?;
    let deadline = Instant::now() + Duration::from_millis(DEADLINE_MS);
    let result = loop {
        let capped = !size_ok(stdout, stderr);
        if capped || Instant::now() >= deadline {
            job.terminate(78).map_err(|_| HostError::Cleanup)?;
            if process
                .wait(Some(Duration::from_secs(5)))
                .map_err(|_| HostError::Cleanup)?
                != WaitOutcome::Signaled
            {
                return Err(HostError::Cleanup);
            }
            break Err(if capped {
                HostError::OutputLimit
            } else {
                HostError::Timeout
            });
        }
        match process
            .wait(Some(Duration::from_millis(20)))
            .map_err(|_| HostError::Boundary)?
        {
            WaitOutcome::Signaled => {
                break if process.exit_code().map_err(|_| HostError::NativeRejected)? == Some(0) {
                    Ok(())
                } else {
                    Err(HostError::NativeRejected)
                }
            }
            WaitOutcome::TimedOut => {}
            WaitOutcome::Abandoned => return Err(HostError::Boundary),
        }
    };
    if job.limits().map_err(|_| HostError::Boundary)? != limits || !size_ok(stdout, stderr) {
        return Err(HostError::Boundary);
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
        .ok_or(HostError::Cleanup)?
        .delete()
        .map_err(|_| HostError::Cleanup)?;
    result
}

#[cfg(target_os = "linux")]
fn native_run(
    stage: &Stage,
    port: u16,
    hash: &str,
    stdout: &Path,
    stderr: &Path,
) -> Result<(), HostError> {
    use crate::child::OwnedChild;
    use std::{
        os::fd::AsRawFd,
        process::{Command, Stdio},
        thread,
    };
    let handles: Vec<_> = (0..140)
        .map(|_| File::open(stage.root.join("fixture/outside.txt")))
        .collect::<Result<_, _>>()
        .map_err(|_| HostError::Boundary)?;
    let fd = handles.last().ok_or(HostError::Boundary)?.as_raw_fd();
    if !(128..=65535).contains(&fd) {
        return Err(HostError::Boundary);
    }
    // Verify the actual synthetic FD's CLOEXEC flag and require EBADF at C entry.
    let fdinfo =
        fs::read_to_string(format!("/proc/self/fdinfo/{fd}")).map_err(|_| HostError::Boundary)?;
    let flags = fdinfo
        .lines()
        .find_map(|line| line.strip_prefix("flags:"))
        .ok_or(HostError::Boundary)?;
    if u64::from_str_radix(flags.trim(), 8).map_err(|_| HostError::Boundary)? & 0o2000000 == 0 {
        return Err(HostError::Boundary);
    }
    let mut cmd = Command::new(stage.root.join(EXE));
    cmd.args([port.to_string(), fd.to_string(), hash.to_string()])
        .current_dir(&stage.root)
        .env_clear()
        .env("PATH", "/usr/bin:/bin")
        .env("LANG", "C.UTF-8")
        .env("NOVA10_WASI_QA_SYNTHETIC", "must-not-be-inherited")
        .stdin(Stdio::null())
        .stdout(File::create_new(stdout).map_err(|_| HostError::Stage)?)
        .stderr(File::create_new(stderr).map_err(|_| HostError::Stage)?);
    let mut child = OwnedChild::adopt(cmd.spawn().map_err(|_| HostError::Boundary)?);
    let deadline = Instant::now() + Duration::from_millis(DEADLINE_MS);
    loop {
        let capped = !size_ok(stdout, stderr);
        if capped || Instant::now() >= deadline {
            child.terminate_and_reap().map_err(|_| HostError::Cleanup)?;
            return Err(if capped {
                HostError::OutputLimit
            } else {
                HostError::Timeout
            });
        }
        if let Some(exit) = child.poll_exit().map_err(|_| HostError::Boundary)? {
            return if exit.success() && size_ok(stdout, stderr) {
                Ok(())
            } else {
                Err(HostError::NativeRejected)
            };
        }
        thread::sleep(Duration::from_millis(20));
    }
}

/// Candidate invocation for the trusted authenticated application adapter only.
/// The caller must authenticate owner consent before issuing the one-shot
/// ConfirmedRun. This checks the exact plan and verified package once more;
/// it cannot be called from a model, generic host action, or shell route.
pub fn run_confirmed_candidate(
    runtime: &VerifiedRuntime,
    scope: &RunScope<'_>,
    snapshot: &[SnapshotFile<'_>],
    confirmation: &mut ConfirmedRun,
) -> Result<HostReport, HostError> {
    if scope.runtime_sha256 != runtime.manifest_sha256()
        || scope.adapter_sha256 != runtime.adapter_sha256()
    {
        confirmation.discard();
        return Err(HostError::Binding);
    }
    let binding = bind(scope, snapshot).map_err(|_| {
        confirmation.discard();
        HostError::Binding
    })?;
    confirmation
        .consume(binding, Instant::now())
        .map_err(|_| HostError::Confirmation)?;
    let source = snapshot
        .iter()
        .find(|f| f.path == scope.entrypoint)
        .ok_or(HostError::Binding)?
        .source;
    // Only the chosen source executes. Other snapshot files are bound but not
    // mapped; there is no user-selected host path or direct output write.
    let hash = format!("{:x}", Sha256::digest(source));
    let stage = Stage::new(runtime, source)?;
    stage.check_unchanged(runtime, source)?;
    let stdout = stage.parent.join("stdout");
    let stderr = stage.parent.join("stderr");
    let result = (|| {
        let listener = listener()?;
        native_run(
            &stage,
            listener
                .local_addr()
                .map_err(|_| HostError::Boundary)?
                .port(),
            &hash,
            &stdout,
            &stderr,
        )?;
        if !matches!(listener.accept(), Err(error) if error.kind() == std::io::ErrorKind::WouldBlock)
        {
            return Err(HostError::Boundary);
        }
        if !read_output(&stderr)?.is_empty() {
            return Err(HostError::NativeRejected);
        }
        let raw = read_output(&stdout)?;
        let marker = b"NOVA10_WASI_REPORT_V1 ";
        let start = raw
            .windows(marker.len())
            .position(|v| v == marker)
            .ok_or(HostError::Report)?;
        let report = parse_report(&raw[start..]).map_err(|_| HostError::Report)?;
        stage.check_unchanged(runtime, source)?;
        Ok(HostReport {
            kind: report.kind,
            fuel: report.fuel,
            stdout: report.stdout.to_vec(),
            stderr: report.stderr.to_vec(),
        })
    })();
    stage.cleanup()?;
    result
}
