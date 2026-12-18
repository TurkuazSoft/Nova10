// Dosya Yolu: REPO_ROOT/crates/nova10-cli/tests/cli.rs
// Amac: CLI davranis testi
// Modul - Rust
// Version: 0.1.7
// Aciklama: CLI davranis testi
// Bagimli Oldugu Katman: Test

use std::process::Command;

const BIN: &str = env!("CARGO_BIN_EXE_nova10");

#[test]
fn version_matches_package() {
    let output = Command::new(BIN).arg("--version").output().unwrap();
    assert!(output.status.success());
    assert_eq!(
        String::from_utf8(output.stdout).unwrap().trim(),
        concat!("NOVA10 ", env!("CARGO_PKG_VERSION"))
    );
}

#[test]
fn unknown_and_extra_arguments_are_rejected() {
    for args in [vec!["execute"], vec!["--help", "extra"]] {
        let status = Command::new(BIN).args(args).output().unwrap().status;
        assert_eq!(status.code(), Some(2));
    }
}

#[test]
fn help_is_read_only_entrypoint() {
    let output = Command::new(BIN).arg("--help").output().unwrap();
    assert!(output.status.success());
    assert!(String::from_utf8(output.stdout)
        .unwrap()
        .contains("Usage: nova10"));
}

#[cfg(all(feature = "experimental-auth", any(target_os = "linux", windows)))]
mod native_startup {
    use super::*;
    use std::{
        fs,
        path::{Path, PathBuf},
        sync::atomic::{AtomicUsize, Ordering},
    };

    static NEXT_DIR: AtomicUsize = AtomicUsize::new(0);

    struct FixtureRoot(PathBuf);

    impl FixtureRoot {
        fn new() -> Self {
            let sequence = NEXT_DIR.fetch_add(1, Ordering::Relaxed);
            let root = std::env::temp_dir().join(format!(
                "nova10-cli-preflight-{}-{sequence}",
                std::process::id()
            ));
            fs::create_dir(&root).unwrap();
            Self(root.canonicalize().unwrap())
        }
    }

    impl Drop for FixtureRoot {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    fn run(root: &Path, python: &Path, once: bool) -> std::process::Output {
        let mut command = Command::new(BIN);
        command
            .arg("run")
            .arg("--app-root")
            .arg(root)
            .arg("--python")
            .arg(python);
        if once {
            command.arg("--once");
        }
        command.output().unwrap()
    }

    #[test]
    fn missing_worker_fails_before_application_start() {
        let fixture = FixtureRoot::new();
        let python = fixture.0.join("not-an-interpreter");
        fs::write(&python, "").unwrap();
        fs::write(fixture.0.join("nova9.py"), "raise SystemExit(9)").unwrap();
        for once in [false, true] {
            let output = run(&fixture.0, &python, once);
            assert_eq!(output.status.code(), Some(1));
            let stderr = String::from_utf8(output.stderr).unwrap();
            assert!(stderr.contains("NOVA10_NATIVE_WORKER_PREFLIGHT_FAILED"));
            assert!(stderr.contains("InvalidEntrypoint"));
            assert!(output.stdout.is_empty());
        }
    }

    #[test]
    fn internal_worker_role_rejects_unknown_profile() {
        let fixture = FixtureRoot::new();
        let output = Command::new(BIN)
            .args(["--internal-observe-worker", "unknown", "--app-root"])
            .arg(&fixture.0)
            .arg("--python")
            .arg(fixture.0.join("unused"))
            .output()
            .unwrap();
        assert_eq!(output.status.code(), Some(2));
    }

    #[test]
    #[ignore = "requires trusted Python interpreter"]
    fn native_launcher_reports_reaped_failed_child() {
        let python = PathBuf::from(
            std::env::var_os("NOVA10_TEST_PYTHON").expect("trusted absolute Python path"),
        );
        let fixture = FixtureRoot::new();
        fs::write(fixture.0.join("goal_worker.py"), "raise SystemExit(17)\n").unwrap();
        let status = Command::new(BIN)
            .args(["--internal-observe-worker", "goal_worker", "--app-root"])
            .arg(&fixture.0)
            .arg("--python")
            .arg(&python)
            .env("NOVA10_WORKER_PARENT_LIFETIME_PIPE", "1")
            .stdin(std::process::Stdio::null())
            .status()
            .unwrap();
        assert_eq!(status.code(), Some(70));
    }

    #[test]
    #[ignore = "requires trusted Python interpreter"]
    fn native_launcher_relays_parent_eof_to_real_child() {
        use std::{
            io::Read,
            process::Stdio,
            thread,
            time::{Duration, Instant},
        };
        let python = PathBuf::from(
            std::env::var_os("NOVA10_TEST_PYTHON").expect("trusted absolute Python path"),
        );
        let fixture = FixtureRoot::new();
        let source = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("..")
            .join("..");
        fs::create_dir(fixture.0.join("tools")).unwrap();
        for relative in [
            "tools/native_worker_probe.py",
            "tools/native_runtime_progress.py",
        ] {
            fs::copy(source.join(relative), fixture.0.join(relative)).unwrap();
        }
        for (profile, file) in [
            ("goal_worker", "goal_worker.py"),
            ("plugin_worker", "plugin_worker.py"),
        ] {
            fs::write(
                fixture.0.join(file),
                "import time\nfrom tools.native_worker_probe import start_runtime_watch\nfrom tools.native_runtime_progress import RuntimeProgress\nprogress = RuntimeProgress()\nstop = start_runtime_watch(progress)\nassert stop is not None\ndeadline = time.monotonic() + 10\nwhile not stop.wait(0.01):\n    assert time.monotonic() < deadline\n    progress.advance()\nprint('WORKER_STOPPED', flush=True)\n",
            )
            .unwrap();
            let mut launcher = Command::new(BIN)
                .args(["--internal-observe-worker", profile, "--app-root"])
                .arg(&fixture.0)
                .arg("--python")
                .arg(&python)
                .env("NOVA10_WORKER_PARENT_LIFETIME_PIPE", "1")
                .stdin(Stdio::piped())
                .stderr(Stdio::piped())
                .spawn()
                .unwrap();
            drop(launcher.stdin.take());
            let mut launcher = {
                // Worker logs after proof go to stderr; retain the launcher handle.
                let output = launcher.stderr.take().unwrap();
                (nova10_runtime::child::OwnedChild::adopt(launcher), output)
            };
            let start = Instant::now();
            let status = loop {
                if let Some(status) = launcher.0.poll_exit().unwrap() {
                    break status;
                }
                assert!(start.elapsed() < Duration::from_secs(12));
                thread::sleep(Duration::from_millis(20));
            };
            assert!(status.success());
            let mut text = String::new();
            launcher.1.read_to_string(&mut text).unwrap();
            assert_eq!(text.trim(), "WORKER_STOPPED");
        }
    }

    #[test]
    #[ignore = "requires trusted Python interpreter"]
    fn canonical_run_preflights_real_bundled_entrypoints() {
        let python = PathBuf::from(
            std::env::var_os("NOVA10_TEST_PYTHON").expect("trusted absolute Python path"),
        );
        assert!(python.is_absolute() && python.is_file());
        let source = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("..")
            .join("..");
        let fixture = FixtureRoot::new();
        fs::create_dir(fixture.0.join("tools")).unwrap();
        for relative in [
            "goal_worker.py",
            "plugin_worker.py",
            "tools/native_worker_probe.py",
            "tools/native_host_lifetime.py",
        ] {
            fs::copy(source.join(relative), fixture.0.join(relative)).unwrap();
        }
        // Never start a live database or provider from a CLI contract test.
        fs::write(
            fixture.0.join("nova9.py"),
            concat!(
                "import os, sys, threading\n",
                "assert os.path.isfile(os.environ['NOVA10_NATIVE_WORKER_HOST'])\n",
                "from tools.native_host_lifetime import start_host_lifetime_watch\n",
                "stop = threading.Event()\n",
                "start_host_lifetime_watch(stop, 0)\n",
                "assert not stop.wait(0.05)\n",
                "print('OBSERVATION_FIXTURE', sys.argv[1:])\n"
            ),
        )
        .unwrap();
        for once in [false, true] {
            let output = run(&fixture.0, &python, once);
            assert!(output.status.success(), "{:?}", output.status);
            let stderr = String::from_utf8(output.stderr).unwrap();
            assert!(stderr.contains("NOVA10_NATIVE_WORKER_PREFLIGHT_OK execution_enabled=false"));
            let stdout = String::from_utf8(output.stdout).unwrap();
            let expected = if once {
                "OBSERVATION_FIXTURE ['--once', '--native-host-observation']"
            } else {
                "OBSERVATION_FIXTURE ['--native-host-observation']"
            };
            assert_eq!(stdout.trim(), expected);
        }
    }
}
