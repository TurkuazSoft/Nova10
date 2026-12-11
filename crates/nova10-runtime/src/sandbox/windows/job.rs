// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/sandbox/windows/job.rs
// Amac: Windows Job Object native custody sozlesmesi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Tek surec limiti, kernel readback ve kontrollu sonlandirma
// Bagimli Oldugu Katman: Runtime | OS

//! Experimental job custody only. No process launch or sandbox admission API.

use win_custody::{Job, JobLimits};

const PROCESS_LIMIT: u32 = 1;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum JobCustodyError {
    CreateFailed,
    QueryFailed,
    LimitsMismatch,
    TerminationFailed,
}

pub struct JobCustody {
    job: Job,
}

/// A successful native termination request, not an observed process exit.
/// Retains the job until dropped. Does not expose a launch or admission path.
#[must_use]
pub struct JobTerminationRequested {
    _job: Job,
    requested_exit_code: u32,
}

impl JobTerminationRequested {
    pub fn requested_exit_code(&self) -> u32 {
        self.requested_exit_code
    }
}

impl JobCustody {
    // @dev-id NOVA10-RUNTIME-034
    // @purpose Tek surec ve kill-on-close limitli native job olusturur.
    // @reason Requested limits kernel readback olmadan yeterli degildir.
    // @contract Empty job only; no process admission, handle export or fallback.
    pub fn create() -> Result<Self, JobCustodyError> {
        let limits = JobLimits::new()
            .kill_on_close(true)
            .active_processes(PROCESS_LIMIT);
        let job = Job::create(&limits).map_err(|_| JobCustodyError::CreateFailed)?;
        let custody = Self { job };
        custody.verify_limits()?;
        Ok(custody)
    }

    pub fn verify_limits(&self) -> Result<(), JobCustodyError> {
        let limits = self
            .job
            .limits()
            .map_err(|_| JobCustodyError::QueryFailed)?;
        if !limits.kills_on_close() || limits.active_process_limit() != Some(PROCESS_LIMIT) {
            return Err(JobCustodyError::LimitsMismatch);
        }
        Ok(())
    }

    // @dev-id NOVA10-RUNTIME-035
    // @purpose Sahip olunan job icin native sonlandirma talebi gonderir.
    // @reason Termination request tek basina process exit kaniti degildir.
    // @contract Consumes custody; caller must independently verify owned process exit.
    pub fn terminate(self, exit_code: u32) -> Result<JobTerminationRequested, JobCustodyError> {
        self.job
            .terminate(exit_code)
            .map_err(|_| JobCustodyError::TerminationFailed)?;
        Ok(JobTerminationRequested {
            _job: self.job,
            requested_exit_code: exit_code,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        identity::{
            capture_windows_process, observe_windows_exit, IdentityError, WindowsExitError,
        },
        sandbox::{deny_unqualified_launch, SandboxBlocker},
    };
    use std::{env, path::PathBuf, thread, time::Duration};
    use win_custody::{AppContainerProfile, Launch, WaitOutcome};

    const FIXTURE_FLAG: &str = "NOVA10_JOB_CUSTODY_FIXTURE";
    const FIXTURE_TEST: &str = "sandbox::windows::job::tests::job_fixture";
    const WAIT: Duration = Duration::from_secs(10);

    #[test]
    fn job_fixture() {
        if env::var_os(FIXTURE_FLAG).is_some() {
            thread::sleep(Duration::from_secs(30));
        }
    }

    fn fixed_launch() -> Launch<'static> {
        let mut launch = Launch::new(env::current_exe().unwrap());
        launch
            .args(["--exact", FIXTURE_TEST])
            .env_clear()
            .env(FIXTURE_FLAG, "1");
        if let Some(root) = env::var_os("SystemRoot") {
            launch.env("SystemRoot", root);
        }
        launch
    }

    // Test profiles persist in Windows unless explicitly deleted. Never delete
    // an existing profile that this fixture did not create.
    struct TestProfile(Option<AppContainerProfile>);

    impl TestProfile {
        fn create() -> Self {
            Self::with_capabilities(&[])
        }

        fn with_capabilities(capabilities: &[&str]) -> Self {
            let mut random = [0_u8; 16];
            getrandom::fill(&mut random).unwrap();
            let name = format!("Nova10.Test.{:032x}", u128::from_be_bytes(random));
            let profile = AppContainerProfile::create_or_open_with_capabilities(
                &name,
                &name,
                &name,
                capabilities,
            )
            .unwrap();
            assert!(profile.was_created(), "unexpected existing test profile");
            Self(Some(profile))
        }

        fn profile(&self) -> &AppContainerProfile {
            self.0.as_ref().unwrap()
        }

        fn delete(mut self) {
            self.0.take().unwrap().delete().unwrap();
        }
    }

    impl Drop for TestProfile {
        fn drop(&mut self) {
            if let Some(profile) = self.0.take() {
                let _ = profile.delete();
            }
        }
    }

    fn fixed_appcontainer_launch(profile: &AppContainerProfile) -> Launch<'_> {
        let root = PathBuf::from(env::var_os("SystemRoot").unwrap());
        assert!(root.is_absolute());
        let system = root.join("System32");
        let executable = system.join("whoami.exe");
        assert!(executable.is_file());
        let local = PathBuf::from(env::var_os("LOCALAPPDATA").unwrap());
        assert!(local.is_absolute());
        let mut launch = Launch::new(executable);
        launch
            .args(["/?"])
            .env_clear()
            .env("SystemRoot", root)
            .env("LOCALAPPDATA", local)
            .current_dir(system)
            .app_container(profile);
        launch
    }

    // @dev-id NOVA10-RUNTIME-036
    // @purpose Native Rust AppContainer ve job olusturma uyumunu askida sinar.
    // @reason Exact SID ve tam capability kaniti olmadan resume yapilamaz.
    // @contract Fixed system fixture; no ACL changes, resume or sandbox admission.
    #[test]
    fn suspended_appcontainer_fixture_remains_denied_and_is_reaped() {
        let profile = TestProfile::create();
        let custody = JobCustody::create().unwrap();
        let mut launch = fixed_appcontainer_launch(profile.profile());
        let child = launch.spawn_suspended_in_job(&custody.job).unwrap();
        assert_eq!(
            child.process().wait(Some(Duration::ZERO)).unwrap(),
            WaitOutcome::TimedOut
        );
        let snapshot = capture_windows_process(child.process(), child.pid()).unwrap();
        assert_eq!(
            observe_windows_exit(child.process(), &snapshot, 80),
            Err(WindowsExitError::StillRunning)
        );
        assert_eq!(
            capture_windows_process(child.process(), child.pid()),
            Ok(snapshot)
        );
        assert_eq!(
            capture_windows_process(child.process(), 0),
            Err(IdentityError::IdentityMismatch)
        );
        assert!(child.process().is_app_container().unwrap());
        assert!(!child.process().has_capability("internetClient").unwrap());
        assert!(launch.spawn_suspended_in_job(&custody.job).is_err());
        custody.verify_limits().unwrap();
        assert_eq!(
            deny_unqualified_launch(),
            SandboxBlocker::AdapterUnqualified
        );
        // Terminate through the job without resuming the initial thread.
        // Keep the original handle for independent exit observation.
        let requested = custody.terminate(80).unwrap();
        assert_eq!(
            child.process().wait(Some(WAIT)).unwrap(),
            WaitOutcome::Signaled
        );
        assert_eq!(observe_windows_exit(child.process(), &snapshot, 80), Ok(()));
        assert_eq!(
            observe_windows_exit(child.process(), &snapshot, 81),
            Err(WindowsExitError::ExitCodeMismatch)
        );
        assert_eq!(
            capture_windows_process(child.process(), child.pid()),
            Err(IdentityError::ChildExited)
        );
        drop(child);
        drop(requested);
        drop(launch);
        profile.delete();
    }

    // @dev-id NOVA10-RUNTIME-038
    // @purpose Named capability sorgusunun pozitif ve negatif kontrolunu sinar.
    // @reason Her zaman false donen sorgu bos capability listesi kaniti degildir.
    // @contract Synthetic suspended process only; no resume, network traffic or ACL grants.
    #[test]
    fn suspended_appcontainer_named_capability_positive_control() {
        const CAPABILITY: &str = "internetClient";
        let profile = TestProfile::with_capabilities(&[CAPABILITY]);
        let custody = JobCustody::create().unwrap();
        let mut launch = fixed_appcontainer_launch(profile.profile());
        let child = launch.spawn_suspended_in_job(&custody.job).unwrap();
        assert_eq!(
            child.process().wait(Some(Duration::ZERO)).unwrap(),
            WaitOutcome::TimedOut
        );
        assert!(child.process().is_app_container().unwrap());
        assert!(child.process().has_capability(CAPABILITY).unwrap());
        assert!(!child
            .process()
            .has_capability("internetClientServer")
            .unwrap());
        assert_eq!(
            deny_unqualified_launch(),
            SandboxBlocker::AdapterUnqualified
        );

        let requested = custody.terminate(81).unwrap();
        assert_eq!(
            child.process().wait(Some(WAIT)).unwrap(),
            WaitOutcome::Signaled
        );
        assert_eq!(child.process().exit_code().unwrap(), Some(81));
        drop(child);
        drop(requested);
        drop(launch);
        profile.delete();
    }

    #[test]
    fn job_custody_rejects_incomplete_limits() {
        for limits in [
            JobLimits::new().kill_on_close(true),
            JobLimits::new().active_processes(PROCESS_LIMIT),
            JobLimits::new().kill_on_close(true).active_processes(2),
        ] {
            let custody = JobCustody {
                job: Job::create(&limits).unwrap(),
            };
            assert_eq!(
                custody.verify_limits(),
                Err(JobCustodyError::LimitsMismatch)
            );
        }
    }

    #[test]
    fn job_custody_terminates_fixed_child_and_keeps_admission_denied() {
        let custody = JobCustody::create().unwrap();
        let mut launch = fixed_launch();
        let child = launch.spawn_in_job(&custody.job).unwrap();
        assert_eq!(
            child.wait(Some(Duration::ZERO)).unwrap(),
            WaitOutcome::TimedOut
        );
        assert!(launch.spawn_in_job(&custody.job).is_err());
        custody.verify_limits().unwrap();
        let requested = custody.terminate(78).unwrap();
        assert_eq!(requested.requested_exit_code(), 78);
        assert_eq!(child.wait(Some(WAIT)).unwrap(), WaitOutcome::Signaled);
        assert_eq!(child.exit_code().unwrap(), Some(78));
        drop(requested);
        assert_eq!(
            deny_unqualified_launch(),
            SandboxBlocker::AdapterUnqualified
        );
    }

    #[test]
    fn exit_observation_rejects_another_process_instance() {
        let first_job = JobCustody::create().unwrap();
        let second_job = JobCustody::create().unwrap();
        let first = fixed_launch().spawn_in_job(&first_job.job).unwrap();
        let second = fixed_launch().spawn_in_job(&second_job.job).unwrap();
        let first_snapshot = capture_windows_process(&first, first.pid().unwrap()).unwrap();
        let second_snapshot = capture_windows_process(&second, second.pid().unwrap()).unwrap();
        let first_request = first_job.terminate(82).unwrap();
        let second_request = second_job.terminate(82).unwrap();
        assert_eq!(first.wait(Some(WAIT)).unwrap(), WaitOutcome::Signaled);
        assert_eq!(second.wait(Some(WAIT)).unwrap(), WaitOutcome::Signaled);
        assert_eq!(observe_windows_exit(&first, &first_snapshot, 82), Ok(()));
        assert_eq!(observe_windows_exit(&second, &second_snapshot, 82), Ok(()));
        assert_eq!(
            observe_windows_exit(&second, &first_snapshot, 82),
            Err(WindowsExitError::IdentityMismatch)
        );
        drop(first_request);
        drop(second_request);
    }

    #[test]
    fn empty_job_termination_request_is_not_process_exit() {
        let custody = JobCustody::create().unwrap();
        let requested = custody.terminate(79).unwrap();
        assert_eq!(requested.requested_exit_code(), 79);
        // An empty job can accept termination without any child exit evidence.
        assert_eq!(
            deny_unqualified_launch(),
            SandboxBlocker::AdapterUnqualified
        );
    }

    #[test]
    fn job_custody_drop_closes_fixed_child() {
        let custody = JobCustody::create().unwrap();
        let child = fixed_launch().spawn_in_job(&custody.job).unwrap();
        assert_eq!(
            child.wait(Some(Duration::ZERO)).unwrap(),
            WaitOutcome::TimedOut
        );
        drop(custody);
        assert_eq!(child.wait(Some(WAIT)).unwrap(), WaitOutcome::Signaled);
        assert!(child.exit_code().unwrap().is_some());
    }
}
