// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/sandbox/linux.rs
// Amac: Linux native no-new-privileges kanit sondasi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Owned child procfs kaydi, sinirli okuma ve instance recheck
// Bagimli Oldugu Katman: Runtime | OS

//! Read-only diagnostic of one kernel flag, never a sandbox admission test.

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

// @dev-id NOVA10-RUNTIME-026
// @purpose Ayni owned child uzerinde kernel NoNewPrivs alanini okur.
// @reason Peer claim veya baslatma argumani izolasyon kaniti degildir.
// @contract Diagnostic only; no filesystem/network isolation or admission.
pub fn inspect_no_new_privileges(child: &mut OwnedChild) -> Result<bool, LinuxProbeError> {
    let snapshot = identity::capture(child).map_err(LinuxProbeError::Identity)?;
    let file = File::open(format!("/proc/{}/status", child.diagnostic_pid()))
        .map_err(|error| LinuxProbeError::ProcessIo(error.kind()))?;
    let mut bytes = Vec::new();
    file.take(MAX_STATUS_BYTES + 1)
        .read_to_end(&mut bytes)
        .map_err(|error| LinuxProbeError::ProcessIo(error.kind()))?;
    let enabled = parse_status(&bytes)?;
    identity::verify(child, &snapshot).map_err(LinuxProbeError::Identity)?;
    Ok(enabled)
}

fn parse_status(bytes: &[u8]) -> Result<bool, LinuxProbeError> {
    let invalid = LinuxProbeError::InvalidStatus;
    if bytes.len() as u64 > MAX_STATUS_BYTES {
        return Err(invalid);
    }
    let mut flag = None;
    for line in bytes.split(|&byte| byte == b'\n') {
        if let Some(value) = line.strip_prefix(b"NoNewPrivs:") {
            if flag.is_some() {
                return Err(invalid);
            }
            let value = std::str::from_utf8(value).map_err(|_| invalid)?;
            flag = Some(match value.trim_ascii() {
                "0" => false,
                "1" => true,
                _ => return Err(invalid),
            });
        }
    }
    flag.ok_or(invalid)
}

#[cfg(test)]
mod tests {
    use super::*;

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
