// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/sandbox.rs
// Amac: Native sandbox fail-closed yeterlilik kontrati
// Modul - Rust
// Version: 0.1.0
// Aciklama: Platform ve izolasyon gereksinimlerini tipli raporlar
// Bagimli Oldugu Katman: Runtime | OS

//! Read-only qualification contract. No sandbox is implemented or admitted.
//! Never infer isolation from a process snapshot or an IPC proof.

#[cfg(all(feature = "coding-wasi", any(windows, target_os = "linux")))]
pub mod coding_host;
#[cfg(any(test, feature = "experimental-auth", feature = "coding-wasi"))]
pub mod coding_plan;
#[cfg(any(test, feature = "experimental-auth", feature = "coding-wasi"))]
pub mod coding_report;
#[cfg(all(feature = "coding-wasi", any(windows, target_os = "linux")))]
pub mod coding_runtime;
#[cfg(target_os = "linux")]
pub mod linux;
#[cfg(windows)]
pub mod windows;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SandboxPlatform {
    Windows,
    Linux,
    Unsupported,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum IsolationRequirement {
    RestrictedProcessIdentity,
    FilesystemBoundary,
    NetworkBoundary,
    DescendantContainment,
    ExplicitHandleInheritance,
    ResourceLimits,
    VerifiedCleanup,
}

pub const REQUIRED_ISOLATION: [IsolationRequirement; 7] = [
    IsolationRequirement::RestrictedProcessIdentity,
    IsolationRequirement::FilesystemBoundary,
    IsolationRequirement::NetworkBoundary,
    IsolationRequirement::DescendantContainment,
    IsolationRequirement::ExplicitHandleInheritance,
    IsolationRequirement::ResourceLimits,
    IsolationRequirement::VerifiedCleanup,
];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SandboxBlocker {
    UnsupportedPlatform,
    AdapterUnqualified,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SandboxReport {
    platform: SandboxPlatform,
    blocker: SandboxBlocker,
}

impl SandboxReport {
    pub fn platform(&self) -> SandboxPlatform {
        self.platform
    }

    pub fn blocker(&self) -> SandboxBlocker {
        self.blocker
    }

    pub fn missing_requirements(&self) -> &'static [IsolationRequirement] {
        &REQUIRED_ISOLATION
    }
}

// @dev-id NOVA10-RUNTIME-024
// @purpose Derleme platformunu sandbox yeterlilik durumundan ayirir.
// @reason Desteklenen OS gercek izolasyon kaniti degildir.
// @contract Read-only; no probe, launch, fallback or capability grant.
pub fn qualification() -> SandboxReport {
    let platform = if cfg!(windows) {
        SandboxPlatform::Windows
    } else if cfg!(target_os = "linux") {
        SandboxPlatform::Linux
    } else {
        SandboxPlatform::Unsupported
    };
    report_for(platform)
}

fn report_for(platform: SandboxPlatform) -> SandboxReport {
    let blocker = match platform {
        SandboxPlatform::Windows | SandboxPlatform::Linux => SandboxBlocker::AdapterUnqualified,
        SandboxPlatform::Unsupported => SandboxBlocker::UnsupportedPlatform,
    };
    SandboxReport { platform, blocker }
}

// @dev-id NOVA10-RUNTIME-025
// @purpose Gercek sandbox adapter yokken baslatma talebini reddeder.
// @reason Normal child sureci sandbox yerine kullanilmamali.
// @contract Infallible denial as a type; no process is spawned.
pub fn deny_unqualified_launch() -> SandboxBlocker {
    qualification().blocker()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn windows_and_linux_remain_unqualified() {
        for platform in [SandboxPlatform::Windows, SandboxPlatform::Linux] {
            let report = report_for(platform);
            assert_eq!(report.platform(), platform);
            assert_eq!(report.blocker(), SandboxBlocker::AdapterUnqualified);
            assert_eq!(report.missing_requirements(), &REQUIRED_ISOLATION);
        }
    }

    #[test]
    fn unsupported_platform_never_falls_back() {
        let report = report_for(SandboxPlatform::Unsupported);
        assert_eq!(report.blocker(), SandboxBlocker::UnsupportedPlatform);
        assert_eq!(report.missing_requirements().len(), 7);
    }

    #[test]
    fn current_platform_reports_denial_without_starting_process() {
        let report = qualification();
        #[cfg(windows)]
        assert_eq!(report.platform(), SandboxPlatform::Windows);
        #[cfg(target_os = "linux")]
        assert_eq!(report.platform(), SandboxPlatform::Linux);
        #[cfg(not(any(windows, target_os = "linux")))]
        assert_eq!(report.platform(), SandboxPlatform::Unsupported);
        assert_eq!(deny_unqualified_launch(), report.blocker());
    }

    #[test]
    fn mandatory_boundaries_are_distinct() {
        for (index, requirement) in REQUIRED_ISOLATION.iter().enumerate() {
            assert!(!REQUIRED_ISOLATION[..index].contains(requirement));
        }
    }
}
