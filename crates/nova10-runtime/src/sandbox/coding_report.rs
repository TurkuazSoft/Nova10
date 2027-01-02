// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/sandbox/coding_report.rs
// Amac: Native host tarafindan cercevelenen gercek guest sonucunu dogrula
// Modul - Rust | BURAK DEV STANDARD
//! A result frame is data, not a grant, command, or proof that a test is correct.
use super::coding_plan::{FUEL_LIMIT, OUTPUT_BYTES};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ExitKind {
    Exit(u8),
    FuelLimit,
    OutputLimit,
    Trap,
    EngineError,
}

#[derive(Debug, PartialEq, Eq)]
pub struct CodingReport<'a> {
    pub kind: ExitKind,
    pub fuel: u64,
    pub stdout: &'a [u8],
    pub stderr: &'a [u8],
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ReportError {
    Header,
    Limit,
    Length,
}

fn decimal(token: &str) -> Result<u64, ReportError> {
    if token.is_empty()
        || !token.bytes().all(|b| b.is_ascii_digit())
        || (token.len() > 1 && token.starts_with('0'))
    {
        return Err(ReportError::Header);
    }
    token.parse().map_err(|_| ReportError::Header)
}

/// Read the native host's single exact length-prefixed report. The caller
/// must separately authenticate and own the process. Guest text is opaque.
pub fn parse_report(raw: &[u8]) -> Result<CodingReport<'_>, ReportError> {
    if raw.len() > OUTPUT_BYTES as usize + 192 {
        return Err(ReportError::Limit);
    }
    let split = raw
        .iter()
        .position(|&byte| byte == b'\n')
        .ok_or(ReportError::Header)?;
    if split > 191 {
        return Err(ReportError::Header);
    }
    let header = std::str::from_utf8(&raw[..split]).map_err(|_| ReportError::Header)?;
    let parts: Vec<_> = header.split(' ').collect();
    if parts.len() != 6 || parts[0] != "NOVA10_WASI_REPORT_V1" {
        return Err(ReportError::Header);
    }
    let kind = parts[1].strip_prefix("kind=").ok_or(ReportError::Header)?;
    let exit = parts[2].strip_prefix("exit=").ok_or(ReportError::Header)?;
    let kind = match (kind, exit) {
        ("EXIT", value) => {
            ExitKind::Exit(u8::try_from(decimal(value)?).map_err(|_| ReportError::Header)?)
        }
        ("FUEL_LIMIT", "-1") => ExitKind::FuelLimit,
        ("OUTPUT_LIMIT", "-1") => ExitKind::OutputLimit,
        ("TRAP", "-1") => ExitKind::Trap,
        ("ENGINE_ERROR", "-1") => ExitKind::EngineError,
        _ => return Err(ReportError::Header),
    };
    let fuel = decimal(parts[3].strip_prefix("fuel=").ok_or(ReportError::Header)?)?;
    let stdout = decimal(
        parts[4]
            .strip_prefix("stdout=")
            .ok_or(ReportError::Header)?,
    )?;
    let stderr = decimal(
        parts[5]
            .strip_prefix("stderr=")
            .ok_or(ReportError::Header)?,
    )?;
    if fuel == 0
        || fuel > FUEL_LIMIT
        || stdout > OUTPUT_BYTES
        || stderr > OUTPUT_BYTES
        || stdout + stderr > OUTPUT_BYTES
    {
        return Err(ReportError::Limit);
    }
    let payload = &raw[split + 1..];
    if payload.len() as u64 != stdout + stderr {
        return Err(ReportError::Length);
    }
    let (stdout, stderr) = payload.split_at(stdout as usize);
    Ok(CodingReport {
        kind,
        fuel,
        stdout,
        stderr,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn opaque_stdout_stderr_and_exact_lengths() {
        let report = parse_report(
            b"NOVA10_WASI_REPORT_V1 kind=EXIT exit=1 fuel=90 stdout=3 stderr=4\nabc\xfferr",
        )
        .unwrap();
        assert_eq!(report.kind, ExitKind::Exit(1));
        assert_eq!(report.stdout, b"abc");
        assert_eq!(report.stderr, b"\xfferr");
        assert_eq!(report.fuel, 90);
        assert_eq!(
            parse_report(b"NOVA10_WASI_REPORT_V1 kind=EXIT exit=0 fuel=90 stdout=1 stderr=0\nxy"),
            Err(ReportError::Length)
        );
    }

    #[test]
    fn limits_and_nonzero_status_are_not_success() {
        let fuel = parse_report(
            b"NOVA10_WASI_REPORT_V1 kind=FUEL_LIMIT exit=-1 fuel=1500000000 stdout=0 stderr=0\n",
        )
        .unwrap();
        assert_eq!(fuel.kind, ExitKind::FuelLimit);
        assert_eq!(
            parse_report(
                b"NOVA10_WASI_REPORT_V1 kind=OUTPUT_LIMIT exit=0 fuel=10 stdout=0 stderr=0\n"
            ),
            Err(ReportError::Header)
        );
        assert_eq!(
            parse_report(b"NOVA10_WASI_REPORT_V1 kind=EXIT exit=0 fuel=90 stdout=4096 stderr=1\n"),
            Err(ReportError::Limit)
        );
        assert_eq!(
            parse_report(b"NOVA10_WASI_REPORT_V1 kind=EXIT exit=00 fuel=90 stdout=0 stderr=0\n"),
            Err(ReportError::Header)
        );
    }
}
