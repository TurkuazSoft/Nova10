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
    use crate::sandbox::{deny_unqualified_launch, SandboxBlocker};
    use std::{env, thread, time::Duration};
    use win_custody::{Launch, WaitOutcome};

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
