// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/main.rs
// Amac: Kanonik Nova10 CLI ve mevcut Python uygulama akisina baglanti
// Modul - Rust
// Version: 0.1.7
// Aciklama: Config, observation lifecycle ve salt okunur operator sorgulari
// Bagimli Oldugu Katman: Core

mod authority_query;
#[cfg(all(feature = "coding-wasi-app-qa", any(windows, target_os = "linux")))]
mod coding_stdio;
#[cfg(all(feature = "ocr-native-app-qa", any(windows, test)))]
mod ocr_raster_stdio;
#[cfg(all(feature = "ocr-native-app-qa", any(windows, test)))]
mod ocr_stdio;
#[cfg(all(feature = "pdf-native-app-qa", any(windows, test)))]
mod pdf_stdio;

use std::{
    env,
    ffi::OsString,
    path::Path,
    process::{Command, ExitCode},
};

const HELP: &str = "NOVA10\nUsage: nova10 [--help | --version]\n       Windows portable QA: nova10.exe (tray), nova10.exe --console (diagnostic), nova10.exe --memory (optional local memory), nova10.exe --postgresql-setup (isolated setup), nova10.exe --postgresql-workspace (isolated data workspace)\n       nova10 run --app-root PATH --python PATH [--once]\n       nova10 check-config --app-root PATH --python PATH\n       nova10 <status|health|resources|drivers|driver-providers|workers|scheduler|goals|completions|actions|assignments|plugins> --app-root PATH --python PATH\n       nova10 <driver|driver-provider|worker|scheduler-request|goal|goal-plan|goal-actions|goal-milestones|goal-completion|action|milestone|milestone-verifications|assignment|plugin|plugin-capabilities|action-authority> ID --app-root PATH --python PATH";

fn invalid_arguments() -> ExitCode {
    eprintln!("{HELP}");
    ExitCode::from(2)
}

// @dev-id NOVA10-CLI-NATIVE-001
// @purpose Run the selected native diagnostic before the canonical observation lifecycle.
// @reason Do not silently fall back after a failed opt-in native check.
// @contract No execution grant, no alternate CLI entrypoint.
#[cfg(all(feature = "experimental-auth", any(target_os = "linux", windows)))]
fn native_worker_preflight(root: &Path, python: &Path) -> bool {
    match nova10_runtime::bundled_worker::preflight_bundled_workers(root, python) {
        Ok(()) => {
            eprintln!("NOVA10_NATIVE_WORKER_PREFLIGHT_OK execution_enabled=false");
            true
        }
        Err(error) => {
            eprintln!("NOVA10_NATIVE_WORKER_PREFLIGHT_FAILED: {error:?}");
            false
        }
    }
}

#[cfg(all(feature = "experimental-auth", not(any(target_os = "linux", windows))))]
fn native_worker_preflight(_root: &Path, _python: &Path) -> bool {
    eprintln!("NOVA10_NATIVE_WORKER_PREFLIGHT_UNSUPPORTED");
    false
}

// @dev-id NOVA10-CLI-NATIVE-002
// @purpose Retain the actual observation application as a native-owned child.
// @contract The lifetime pipe carries no data, command or execution permission.
#[cfg(feature = "experimental-auth")]
fn run_owned_application(command: &mut Command) -> ExitCode {
    use nova10_runtime::child::OwnedChild;
    use std::process::Stdio;

    let Ok(native_host) = env::current_exe() else {
        eprintln!("NOVA10_NATIVE_WORKER_HOST_INVALID");
        return ExitCode::from(1);
    };
    command
        .arg("--native-host-observation")
        .env("NOVA10_NATIVE_WORKER_HOST", native_host)
        .stdin(Stdio::piped());
    let mut child = match command.spawn() {
        Ok(child) => child,
        Err(_) => {
            eprintln!("NOVA10_APPLICATION_UNAVAILABLE");
            return ExitCode::from(1);
        }
    };
    let lifetime = child.stdin.take();
    let mut owned = OwnedChild::adopt(child);
    // Child::wait closes the stdin it owns; retain the original writer
    // separately until the foreground application exits.
    let Some(_lifetime) = lifetime else {
        eprintln!("NOVA10_NATIVE_HOST_PIPE_MISSING");
        if let Err(error) = owned.terminate_and_reap() {
            eprintln!("NOVA10_APPLICATION_CLEANUP_FAILED: {:?}", error.kind());
        }
        return ExitCode::from(1);
    };
    match owned.wait_for_exit() {
        Ok(status) if status.success() => ExitCode::SUCCESS,
        Ok(_) => ExitCode::from(1),
        Err(error) => {
            eprintln!("NOVA10_APPLICATION_WAIT_FAILED: {:?}", error.kind());
            if let Err(cleanup) = owned.terminate_and_reap() {
                eprintln!("NOVA10_APPLICATION_CLEANUP_FAILED: {:?}", cleanup.kind());
            }
            ExitCode::from(1)
        }
    }
}

fn launch(
    root: &Path,
    python: &Path,
    script_name: &str,
    arguments: &[&str],
    replace_process: bool,
) -> ExitCode {
    if !root.is_absolute() || !python.is_absolute() || !python.is_file() {
        eprintln!("NOVA10_APPLICATION_PATH_INVALID");
        return ExitCode::from(2);
    }
    let Ok(root) = root.canonicalize() else {
        eprintln!("NOVA10_APPLICATION_PATH_INVALID");
        return ExitCode::from(2);
    };
    let script = root.join(script_name);
    if !root.is_dir() || !script.is_file() || script.canonicalize().ok().as_ref() != Some(&script) {
        eprintln!("NOVA10_APPLICATION_ENTRYPOINT_MISSING");
        return ExitCode::from(2);
    }

    // Both run and run --once select the foreground lifecycle. Config checks
    // and read-only queries must not spawn native diagnostic workers.
    #[cfg(feature = "experimental-auth")]
    if replace_process && !native_worker_preflight(&root, python) {
        return ExitCode::from(1);
    }

    // Only fixed local application operations are mapped by dispatch.
    // The operator selects both trusted absolute paths.
    let mut command = Command::new(python);
    command
        .args(["-E", "-s", "-B"])
        .arg(script)
        .args(arguments)
        .current_dir(root);

    #[cfg(feature = "experimental-auth")]
    if replace_process {
        return run_owned_application(&mut command);
    }

    // Non-native Unix builds retain the original foreground exec behavior.
    // In native builds the observation child is retained above.
    #[cfg(unix)]
    if replace_process {
        use std::os::unix::process::CommandExt;
        let _error = command.exec();
        eprintln!("NOVA10_APPLICATION_UNAVAILABLE");
        return ExitCode::from(1);
    }

    #[cfg(not(unix))]
    let _ = replace_process;

    match command.status() {
        Ok(status) if status.success() => ExitCode::SUCCESS,
        Ok(_) => ExitCode::from(1),
        Err(_) => {
            eprintln!("NOVA10_APPLICATION_UNAVAILABLE");
            ExitCode::from(1)
        }
    }
}

fn dispatch(command: &OsString, root: &Path, python: &Path) -> ExitCode {
    match command.to_str() {
        Some("check-config") => launch(root, python, "nova9.py", &["--check-config"], false),
        Some("run") => launch(root, python, "nova9.py", &[], true),
        Some(
            name @ ("status" | "health" | "resources" | "drivers" | "driver-providers" | "workers"
            | "scheduler" | "goals" | "completions" | "actions" | "assignments" | "plugins"),
        ) => launch(root, python, "nova9ctl.py", &[name], false),
        _ => invalid_arguments(),
    }
}

#[cfg(all(feature = "experimental-auth", any(target_os = "linux", windows)))]
fn supervise_worker(root: &Path, python: &Path, profile: &str) -> ExitCode {
    use nova10_runtime::bundled_worker::{
        supervise_observation_worker, BundledWorkerKind, ObservationWorkerError,
    };
    // Internal launcher contract: 0 = successful child exit; 70 = failed
    // child or supervision but direct-child reap confirmed; all others unknown.
    const CONFIRMED_FAILED_EXIT: u8 = 70;
    let kind = match profile {
        "goal_worker" => BundledWorkerKind::Goal,
        "plugin_worker" => BundledWorkerKind::Plugin,
        _ => return invalid_arguments(),
    };
    match supervise_observation_worker(root, python, kind) {
        Ok(status) if status.success() => ExitCode::SUCCESS,
        Ok(_) => ExitCode::from(CONFIRMED_FAILED_EXIT),
        Err(error) => {
            eprintln!("NOVA10_NATIVE_WORKER_SUPERVISION_FAILED: {error:?}");
            if matches!(
                error,
                ObservationWorkerError::StartupProof(
                    nova10_runtime::process_proof::AttemptFailure {
                        cleanup_error: None,
                        ..
                    }
                ) | ObservationWorkerError::Monitor { cleanup: None, .. }
                    | ObservationWorkerError::Wait { cleanup: None, .. }
                    | ObservationWorkerError::ParentStopTimeout { cleanup: None }
                    | ObservationWorkerError::RuntimePulse { cleanup: None, .. }
            ) {
                ExitCode::from(CONFIRMED_FAILED_EXIT)
            } else {
                ExitCode::from(1)
            }
        }
    }
}

fn dispatch_detail(
    command: &OsString,
    identifier: &OsString,
    root: &Path,
    python: &Path,
) -> ExitCode {
    let Some(identifier) = identifier.to_str().filter(|value| !value.is_empty()) else {
        return invalid_arguments();
    };
    match command.to_str() {
        // Internal child role of the same executable; never grants execution.
        #[cfg(all(feature = "experimental-auth", any(target_os = "linux", windows)))]
        Some("--internal-observe-worker") => supervise_worker(root, python, identifier),
        Some("action-authority") => authority_query::run(root, python, identifier),
        Some(
            name @ ("driver"
            | "driver-provider"
            | "worker"
            | "scheduler-request"
            | "goal"
            | "goal-plan"
            | "goal-actions"
            | "goal-milestones"
            | "goal-completion"
            | "action"
            | "milestone"
            | "milestone-verifications"
            | "assignment"
            | "plugin"
            | "plugin-capabilities"),
        ) => launch(
            root,
            python,
            "nova9ctl.py",
            &["--", name, identifier],
            false,
        ),
        _ => invalid_arguments(),
    }
}

// @dev-id NOVA10-CLI-WIN-PORTABLE-001
// @contract No arguments in a packaged default Windows build use the same
// canonical observation lifecycle; never infer a Python executable from PATH.
#[cfg(all(windows, not(feature = "experimental-auth")))]
fn portable_desktop(
    tray: bool,
    memory: bool,
    postgresql_setup: bool,
    postgresql_workspace: bool,
) -> ExitCode {
    use std::io::{self, IsTerminal};
    let status = (|| {
        let exe = env::current_exe().ok()?.canonicalize().ok()?;
        let root = exe.parent()?;
        if !root.join("package-manifest.json").is_file() {
            eprintln!(
                "NOVA10_PORTABLE_PACKAGE_MISSING: Extract the complete QA ZIP before starting."
            );
            return Some(ExitCode::from(2));
        }
        let python = root.join("runtime").join("python").join("python.exe");
        let app = root.join("app");
        if app.canonicalize().ok().as_ref() != Some(&app)
            || python.canonicalize().ok().as_ref() != Some(&python)
        {
            eprintln!(
                "NOVA10_PORTABLE_PACKAGE_MISSING: Extract the complete QA ZIP before starting."
            );
            return Some(ExitCode::from(2));
        }
        let mode = if postgresql_workspace {
            "--portable-postgresql-workspace"
        } else if postgresql_setup {
            "--portable-postgresql-setup"
        } else if memory {
            "--portable-memory"
        } else if tray {
            "--portable-tray"
        } else {
            "--portable-qa"
        };
        Some(launch(&app, &python, "nova9.py", &[mode], true))
    })()
    .unwrap_or_else(|| {
        eprintln!("NOVA10_APPLICATION_PATH_INVALID");
        ExitCode::from(2)
    });
    if !tray && status != ExitCode::SUCCESS && io::stdin().is_terminal() {
        eprintln!("Nova10 could not start. Press Enter to close.");
        let _ = io::stdin().read_line(&mut String::new());
    }
    status
}

// Internal read-only package prerequisite; never launches or grants authority.
#[cfg(all(feature = "coding-wasi", any(windows, target_os = "linux")))]
fn coding_runtime_status(require_notices: bool) -> ExitCode {
    match nova10_runtime::sandbox::coding_runtime::verify_installed_candidate() {
        Ok(runtime) => {
            if require_notices && runtime.file("licenses/THIRD-PARTY-NOTICES.zip").is_none() {
                eprintln!("NOVA10_CODING_RUNTIME_UNAVAILABLE MissingNotices");
                return ExitCode::from(1);
            }
            println!("NOVA10_CODING_RUNTIME_VERIFIED manifest={} inventory={} adapter={} files={} execution_admitted=false distribution_ready=false",
                runtime.manifest_sha256(), runtime.inventory_sha256(), runtime.adapter_sha256(), runtime.file_count());
            ExitCode::SUCCESS
        }
        Err(error) => {
            eprintln!("NOVA10_CODING_RUNTIME_UNAVAILABLE {error:?}");
            ExitCode::from(1)
        }
    }
}

// Explicit fixed-source QA entrypoint only. No caller-supplied source,
// digest, package location, command, interpreter or user execution authority.
#[cfg(all(feature = "coding-wasi-qa", any(windows, target_os = "linux")))]
fn coding_runtime_fixed_qa() -> ExitCode {
    use nova10_runtime::sandbox::{
        coding_host::{run_confirmed_candidate, HostError},
        coding_plan::{bind, ConfirmedRun, RunScope, SnapshotFile},
        coding_report::ExitKind,
        coding_runtime::verify_installed_candidate,
    };
    let result = (|| {
        let runtime = verify_installed_candidate().map_err(|e| format!("runtime {e:?}"))?;
        let scope = RunScope {
            conversation: "00000000000000000000000000000000",
            revision: "11111111111111111111111111111111",
            manifest_sha256: "2222222222222222222222222222222222222222222222222222222222222222",
            entrypoint: "source.py",
            runtime_sha256: runtime.manifest_sha256(),
            adapter_sha256: runtime.adapter_sha256(),
        };
        let source = [SnapshotFile {
            path: "source.py",
            source: b"print('Nova10 installed runner', 17 * 19)\n",
        }];
        let binding = bind(&scope, &source).map_err(|e| format!("binding {e:?}"))?;
        let mut confirmed =
            ConfirmedRun::issue(binding, binding.digest_bytes(), std::time::Instant::now())
                .map_err(|e| format!("confirmation {e:?}"))?;
        let report = run_confirmed_candidate(&runtime, &scope, &source, &mut confirmed)
            .map_err(|e| format!("native {e:?}"))?;
        if report.kind != ExitKind::Exit(0)
            || report.stdout != b"Nova10 installed runner 323\n"
            || !report.stderr.is_empty()
        {
            return Err(format!(
                "report {:?} / {} / {}",
                report.kind,
                report.stdout.len(),
                report.stderr.len()
            ));
        }
        if run_confirmed_candidate(&runtime, &scope, &source, &mut confirmed)
            != Err(HostError::Confirmation)
        {
            return Err("replay not refused".to_owned());
        }
        println!("NOVA10_INSTALLED_FIXED_RUN_PASS fuel={} stdout={} replay=refused execution_admitted=false distribution_ready=false", report.fuel, report.stdout.len());
        Ok(())
    })();
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("NOVA10_INSTALLED_FIXED_RUN_FAILED {error}");
            ExitCode::from(1)
        }
    }
}

fn main() -> ExitCode {
    let args: Vec<OsString> = env::args_os().skip(1).collect();
    match args.as_slice() {
        #[cfg(all(windows, feature = "ocr-native-app-qa"))]
        [arg] if arg == "--ocr-runtime-status-qa" => ocr_stdio::status(),
        #[cfg(all(windows, feature = "ocr-native-app-qa"))]
        [arg] if arg == "--ocr-read-stdio-qa" => ocr_stdio::run(),
        #[cfg(all(windows, feature = "ocr-native-app-qa"))]
        [arg] if arg == "--ocr-raster-runtime-status-qa" => ocr_raster_stdio::status(),
        #[cfg(all(windows, feature = "ocr-native-app-qa"))]
        [arg] if arg == "--ocr-raster-read-stdio-qa" => ocr_raster_stdio::run(),
        #[cfg(all(windows, feature = "pdf-native-app-qa"))]
        [arg] if arg == "--pdf-runtime-status-qa" => pdf_stdio::status(),
        #[cfg(all(windows, feature = "pdf-native-app-qa"))]
        [arg] if arg == "--pdf-read-stdio-qa" => pdf_stdio::run(),
        #[cfg(all(feature = "coding-wasi", any(windows, target_os = "linux")))]
        [arg] if arg == "--coding-runtime-status" => coding_runtime_status(false),
        #[cfg(all(feature = "coding-wasi-app-qa", any(windows, target_os = "linux")))]
        [arg] if arg == "--coding-app-status-qa" => coding_runtime_status(true),
        #[cfg(all(feature = "coding-wasi-qa", any(windows, target_os = "linux")))]
        [arg] if arg == "--coding-runtime-fixed-qa" => coding_runtime_fixed_qa(),
        #[cfg(all(feature = "coding-wasi-app-qa", any(windows, target_os = "linux")))]
        [arg] if arg == "--coding-run-stdio-qa" => coding_stdio::run(),
        #[cfg(all(windows, not(feature = "experimental-auth")))]
        [] => portable_desktop(true, false, false, false),
        #[cfg(all(windows, not(feature = "experimental-auth")))]
        [arg] if arg == "--console" => portable_desktop(false, false, false, false),
        #[cfg(all(windows, not(feature = "experimental-auth")))]
        [arg] if arg == "--memory" => portable_desktop(false, true, false, false),
        #[cfg(all(windows, not(feature = "experimental-auth")))]
        [arg] if arg == "--postgresql-setup" => portable_desktop(false, false, true, false),
        #[cfg(all(windows, not(feature = "experimental-auth")))]
        [arg] if arg == "--postgresql-workspace" => portable_desktop(false, false, false, true),
        #[cfg(not(all(windows, not(feature = "experimental-auth"))))]
        [] => {
            println!("{HELP}");
            ExitCode::SUCCESS
        }
        [arg] if arg == "--version" => {
            println!("NOVA10 {}", env!("CARGO_PKG_VERSION"));
            ExitCode::SUCCESS
        }
        [arg] if arg == "--help" => {
            println!("{HELP}");
            ExitCode::SUCCESS
        }
        [command, root_flag, root, python_flag, python]
            if root_flag == "--app-root" && python_flag == "--python" =>
        {
            dispatch(command, Path::new(root), Path::new(python))
        }
        [command, identifier, root_flag, root, python_flag, python]
            if root_flag == "--app-root" && python_flag == "--python" =>
        {
            dispatch_detail(command, identifier, Path::new(root), Path::new(python))
        }
        [command, root_flag, root, python_flag, python, once]
            if command == "run"
                && root_flag == "--app-root"
                && python_flag == "--python"
                && once == "--once" =>
        {
            launch(
                Path::new(root),
                Path::new(python),
                "nova9.py",
                &["--once"],
                true,
            )
        }
        _ => invalid_arguments(),
    }
}
