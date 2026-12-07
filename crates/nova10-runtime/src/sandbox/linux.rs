// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/sandbox/linux.rs
// Amac: Linux native no-new-privileges kanit sondasi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Owned child procfs kaydi, sinirli okuma ve instance recheck
// Bagimli Oldugu Katman: Runtime | OS

//! Read-only kernel privilege diagnostics, never a sandbox admission test.

use crate::{
    child::OwnedChild,
    identity::{self, IdentityError},
};
use std::{
    fs::File,
    io::{self, Read},
};

const MAX_STATUS_BYTES: u64 = 65_536;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LinuxProbeError {
    Identity(IdentityError),
    ProcessIo(io::ErrorKind),
    InvalidStatus,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct LinuxPrivilegeStatus {
    pub no_new_privileges: bool,
    pub effective: u64,
    pub permitted: u64,
    pub inheritable: u64,
    pub ambient: u64,
    pub bounding: u64,
}

impl LinuxPrivilegeStatus {
    /// Does not include the bounding set or establish full isolation.
    pub fn active_capabilities_empty(&self) -> bool {
        self.effective == 0 && self.permitted == 0 && self.inheritable == 0 && self.ambient == 0
    }

    // @dev-id NOVA10-RUNTIME-029
    // @purpose Bounding set dahil tum gozlenen capability mask'lerini denetler.
    // @reason NoNewPrivs tek basina mevcut capability'leri kaldirmaz.
    // @contract Observed task only; not proof of full sandbox or all-thread isolation.
    pub fn all_capability_sets_empty(&self) -> bool {
        self.active_capabilities_empty() && self.bounding == 0
    }
}

// @dev-id NOVA10-RUNTIME-026
// @purpose Ayni owned child uzerinde kernel NoNewPrivs alanini okur.
// @reason Peer claim veya baslatma argumani izolasyon kaniti degildir.
// @contract Diagnostic only; no filesystem/network isolation or admission.
pub fn inspect_no_new_privileges(child: &mut OwnedChild) -> Result<bool, LinuxProbeError> {
    inspect_status(child, parse_status)
}

// @dev-id NOVA10-RUNTIME-028
// @purpose Kernel capability set'lerini ayni status kaydindan okur.
// @reason NoNewPrivs mevcut capability'leri kaldirmaz.
// @contract Diagnostic only; no admission or all-thread attestation.
pub fn inspect_privilege_status(
    child: &mut OwnedChild,
) -> Result<LinuxPrivilegeStatus, LinuxProbeError> {
    inspect_status(child, parse_privilege_status)
}

fn inspect_status<T>(
    child: &mut OwnedChild,
    parse: impl FnOnce(&[u8]) -> Result<T, LinuxProbeError>,
) -> Result<T, LinuxProbeError> {
    let snapshot = identity::capture(child).map_err(LinuxProbeError::Identity)?;
    let file = File::open(format!("/proc/{}/status", child.diagnostic_pid()))
        .map_err(|error| LinuxProbeError::ProcessIo(error.kind()))?;
    let mut bytes = Vec::new();
    file.take(MAX_STATUS_BYTES + 1)
        .read_to_end(&mut bytes)
        .map_err(|error| LinuxProbeError::ProcessIo(error.kind()))?;
    let value = parse(&bytes)?;
    identity::verify(child, &snapshot).map_err(LinuxProbeError::Identity)?;
    Ok(value)
}

fn status_field<'a>(bytes: &'a [u8], name: &[u8]) -> Result<&'a str, LinuxProbeError> {
    let invalid = LinuxProbeError::InvalidStatus;
    if bytes.len() as u64 > MAX_STATUS_BYTES {
        return Err(invalid);
    }
    let mut field = None;
    for line in bytes.split(|&byte| byte == b'\n') {
        if let Some(value) = line.strip_prefix(name) {
            if field.is_some() {
                return Err(invalid);
            }
            field = Some(
                std::str::from_utf8(value)
                    .map_err(|_| invalid)?
                    .trim_ascii(),
            );
        }
    }
    field.ok_or(invalid)
}

fn parse_status(bytes: &[u8]) -> Result<bool, LinuxProbeError> {
    match status_field(bytes, b"NoNewPrivs:")? {
        "0" => Ok(false),
        "1" => Ok(true),
        _ => Err(LinuxProbeError::InvalidStatus),
    }
}

fn parse_capability_set(bytes: &[u8], name: &[u8]) -> Result<u64, LinuxProbeError> {
    let field = status_field(bytes, name)?;
    if field.len() != 16 || !field.bytes().all(|byte| byte.is_ascii_hexdigit()) {
        return Err(LinuxProbeError::InvalidStatus);
    }
    u64::from_str_radix(field, 16).map_err(|_| LinuxProbeError::InvalidStatus)
}

fn parse_privilege_status(bytes: &[u8]) -> Result<LinuxPrivilegeStatus, LinuxProbeError> {
    Ok(LinuxPrivilegeStatus {
        no_new_privileges: parse_status(bytes)?,
        effective: parse_capability_set(bytes, b"CapEff:")?,
        permitted: parse_capability_set(bytes, b"CapPrm:")?,
        inheritable: parse_capability_set(bytes, b"CapInh:")?,
        ambient: parse_capability_set(bytes, b"CapAmb:")?,
        bounding: parse_capability_set(bytes, b"CapBnd:")?,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    const EMPTY_CAPS: &[u8] = b"NoNewPrivs:\t1\n\
CapEff:\t0000000000000000\n\
CapPrm:\t0000000000000000\n\
CapInh:\t0000000000000000\n\
CapAmb:\t0000000000000000\n\
CapBnd:\t00000000000000ff\n";

    #[test]
    fn distinguishes_active_and_bounding_capabilities() {
        let status = parse_privilege_status(EMPTY_CAPS).unwrap();
        assert!(status.no_new_privileges);
        assert!(status.active_capabilities_empty());
        assert_eq!(status.bounding, 255);
        assert!(!status.all_capability_sets_empty());
        let mut active = status;
        active.bounding = 0;
        assert!(active.all_capability_sets_empty());
        active.effective = 1;
        assert!(!active.all_capability_sets_empty());
        assert!(!active.active_capabilities_empty());
        active.effective = 0;
        active.permitted = 1;
        assert!(!active.active_capabilities_empty());
        active.permitted = 0;
        active.inheritable = 1;
        assert!(!active.active_capabilities_empty());
        active.inheritable = 0;
        active.ambient = 1;
        assert!(!active.active_capabilities_empty());
    }

    #[test]
    fn malformed_capability_records_fail_closed() {
        for bytes in [
            &b"CapEff:\t0\n"[..],
            &b"CapEff:\t000000000000000g\n"[..],
            &b"CapEff:\t00000000000000000\n"[..],
            &b"CapEff:\t0000000000000000\nCapEff:\t0000000000000000\n"[..],
        ] {
            assert_eq!(
                parse_capability_set(bytes, b"CapEff:"),
                Err(LinuxProbeError::InvalidStatus)
            );
        }
        assert_eq!(
            parse_privilege_status(b"NoNewPrivs:\t1\n"),
            Err(LinuxProbeError::InvalidStatus)
        );
    }

    #[test]
    fn accepts_only_explicit_kernel_flag() {
        assert_eq!(parse_status(b"Name:\tx\nNoNewPrivs:\t1\n"), Ok(true));
        assert_eq!(parse_status(b"NoNewPrivs:\t0\n"), Ok(false));
        assert_eq!(parse_status(b"Name:\t\xff\nNoNewPrivs:\t1\n"), Ok(true));
    }

    #[test]
    fn missing_duplicate_or_malformed_flag_is_rejected() {
        for bytes in [
            &b"Name:\tx\n"[..],
            &b"NoNewPrivs:\t2\n"[..],
            &b"NoNewPrivs:\t01\n"[..],
            &b"NoNewPrivs:\t1 extra\n"[..],
            &b"NoNewPrivs:\t1\nNoNewPrivs:\t1\n"[..],
            &b"NoNewPrivs:\t\xff\n"[..],
        ] {
            assert_eq!(parse_status(bytes), Err(LinuxProbeError::InvalidStatus));
        }
        let oversized = vec![0; MAX_STATUS_BYTES as usize + 1];
        assert_eq!(
            parse_status(&oversized),
            Err(LinuxProbeError::InvalidStatus)
        );
    }
}
