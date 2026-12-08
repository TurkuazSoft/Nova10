// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/sandbox/windows.rs
// Amac: Windows network gozlemini policy kanitindan ayirir
// Modul - Rust
// Version: 0.1.0
// Aciklama: Winsock hata siniflandirmasi, fail-closed tanisal sonuc
// Bagimli Oldugu Katman: Runtime | OS

//! Read-only diagnostics. Neither outcome grants sandbox admission.

#[cfg(feature = "experimental-auth")]
pub mod job;

use std::io;

const WSAEACCES: i32 = 10013;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LoopbackObservation {
    AccessDenied,
    TimedOut,
}

// @dev-id NOVA10-RUNTIME-033
// @purpose Kesin erisim reddi ile yerel zaman asimini ayri siniflandirir.
// @reason Timeout tek basina kernel policy kaniti degildir.
// @contract Only diagnostic classification; no fallback or admission.
pub fn classify_loopback_error(error: &io::Error) -> Option<LoopbackObservation> {
    if error.raw_os_error() == Some(WSAEACCES) {
        Some(LoopbackObservation::AccessDenied)
    } else if error.raw_os_error().is_none() && error.kind() == io::ErrorKind::TimedOut {
        Some(LoopbackObservation::TimedOut)
    } else {
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn explicit_denial_is_distinct_from_timeout() {
        assert_eq!(
            classify_loopback_error(&io::Error::from_raw_os_error(WSAEACCES)),
            Some(LoopbackObservation::AccessDenied)
        );
        assert_eq!(
            classify_loopback_error(&io::Error::from(io::ErrorKind::TimedOut)),
            Some(LoopbackObservation::TimedOut)
        );
    }

    #[test]
    fn unrelated_errors_do_not_qualify() {
        for code in [5, 10060, 10061] {
            assert_eq!(
                classify_loopback_error(&io::Error::from_raw_os_error(code)),
                None
            );
        }
        assert_eq!(
            classify_loopback_error(&io::Error::from(io::ErrorKind::PermissionDenied)),
            None
        );
    }
}
