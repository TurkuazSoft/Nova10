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

// A top-level profile SID is S-1-15-2 followed by seven u32 values.
// See Microsoft AppContainer SID constants and the package SID explanation:
// https://learn.microsoft.com/en-us/windows/win32/secauthz/app-container-sid-constants
// https://devblogs.microsoft.com/oldnewthing/20220502-00/?p=106550
const PROFILE_SID_BYTES: usize = 40;
const PROFILE_SID_PREFIX: [u8; 12] = [1, 8, 0, 0, 0, 0, 0, 15, 2, 0, 0, 0];
const TOKEN_PRIMARY: u32 = 1;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TokenFieldError {
    InvalidExpectedSid,
    NotPrimary,
    InvalidAppContainerFlag,
    NotAppContainer,
    MissingSid,
    InvalidObservedSid,
    SidMismatch,
    NonemptyCapabilities,
}

/// Unattested field values for diagnostic classification only.
/// A matching record does not prove the source, liveness or ownership of a
/// token. No caller-provided record can authorize execution.
pub struct TokenFields<'a> {
    pub token_type: u32,
    pub appcontainer_flag: u32,
    pub sid: Option<&'a [u8]>,
    pub capability_count: u32,
}

fn is_profile_sid(sid: &[u8]) -> bool {
    sid.len() == PROFILE_SID_BYTES && sid.starts_with(&PROFILE_SID_PREFIX)
}

// @dev-id NOVA10-RUNTIME-039
// @purpose Kopyalanmis Windows token alanlarini fail-closed siniflandirir.
// @reason Named capability ve SID prefix tek basina exact identity kaniti degildir.
// @contract Pure diagnostic; no OS query, receipt, launch or admission.
pub fn classify_profile_token_fields(
    expected_sid: &[u8],
    fields: TokenFields<'_>,
) -> Result<(), TokenFieldError> {
    if !is_profile_sid(expected_sid) {
        return Err(TokenFieldError::InvalidExpectedSid);
    }
    if fields.token_type != TOKEN_PRIMARY {
        return Err(TokenFieldError::NotPrimary);
    }
    match fields.appcontainer_flag {
        0 => return Err(TokenFieldError::NotAppContainer),
        1 => {}
        _ => return Err(TokenFieldError::InvalidAppContainerFlag),
    }
    let sid = fields.sid.ok_or(TokenFieldError::MissingSid)?;
    if !is_profile_sid(sid) {
        return Err(TokenFieldError::InvalidObservedSid);
    }
    if sid != expected_sid {
        return Err(TokenFieldError::SidMismatch);
    }
    if fields.capability_count != 0 {
        return Err(TokenFieldError::NonemptyCapabilities);
    }
    Ok(())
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

    fn profile_sid() -> [u8; PROFILE_SID_BYTES] {
        let mut sid = [7; PROFILE_SID_BYTES];
        sid[..PROFILE_SID_PREFIX.len()].copy_from_slice(&PROFILE_SID_PREFIX);
        sid
    }

    fn fields(sid: &[u8]) -> TokenFields<'_> {
        TokenFields {
            token_type: TOKEN_PRIMARY,
            appcontainer_flag: 1,
            sid: Some(sid),
            capability_count: 0,
        }
    }

    #[test]
    fn exact_matching_fields_remain_diagnostic_only() {
        let sid = profile_sid();
        assert_eq!(classify_profile_token_fields(&sid, fields(&sid)), Ok(()));
        assert_eq!(
            crate::sandbox::deny_unqualified_launch(),
            crate::sandbox::SandboxBlocker::AdapterUnqualified
        );
    }

    #[test]
    fn rejects_wrong_identity_and_nonempty_capabilities() {
        let sid = profile_sid();
        let mut other = sid;
        other[PROFILE_SID_BYTES - 1] ^= 1;
        assert_eq!(
            classify_profile_token_fields(&sid, fields(&other)),
            Err(TokenFieldError::SidMismatch)
        );
        for count in [1, u32::MAX] {
            let mut observed = fields(&sid);
            observed.capability_count = count;
            assert_eq!(
                classify_profile_token_fields(&sid, observed),
                Err(TokenFieldError::NonemptyCapabilities)
            );
        }
    }

    #[test]
    fn rejects_invalid_token_type_flag_and_missing_sid() {
        let sid = profile_sid();
        let mut observed = fields(&sid);
        observed.token_type = 2;
        assert_eq!(
            classify_profile_token_fields(&sid, observed),
            Err(TokenFieldError::NotPrimary)
        );
        for (flag, error) in [
            (0, TokenFieldError::NotAppContainer),
            (2, TokenFieldError::InvalidAppContainerFlag),
        ] {
            let mut observed = fields(&sid);
            observed.appcontainer_flag = flag;
            assert_eq!(classify_profile_token_fields(&sid, observed), Err(error));
        }
        let mut observed = fields(&sid);
        observed.sid = None;
        assert_eq!(
            classify_profile_token_fields(&sid, observed),
            Err(TokenFieldError::MissingSid)
        );
    }

    #[test]
    fn rejects_malformed_sid_on_both_sides() {
        let sid = profile_sid();
        for length in 0..PROFILE_SID_BYTES {
            let short = &sid[..length];
            assert_eq!(
                classify_profile_token_fields(short, fields(&sid)),
                Err(TokenFieldError::InvalidExpectedSid)
            );
            assert_eq!(
                classify_profile_token_fields(&sid, fields(short)),
                Err(TokenFieldError::InvalidObservedSid)
            );
        }
        let mut long = sid.to_vec();
        long.push(0);
        assert_eq!(
            classify_profile_token_fields(&sid, fields(&long)),
            Err(TokenFieldError::InvalidObservedSid)
        );
        for index in 0..PROFILE_SID_PREFIX.len() {
            let mut malformed = sid;
            malformed[index] ^= 1;
            assert_eq!(
                classify_profile_token_fields(&sid, fields(&malformed)),
                Err(TokenFieldError::InvalidObservedSid)
            );
        }
    }
}
