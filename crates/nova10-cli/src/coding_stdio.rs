// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/coding_stdio.rs
// Amac: Yetkili yerel WebUI adaptorunun sinirli kaynak snapshot tasimasi
// Modul - Rust | BURAK DEV STANDARD
//! QA-only compile feature. No host paths, shell, arbitrary executable, or
//! native control-plane authority. The trusted local UI adapter authenticates
//! the explicit operator confirmation before calling this bounded bridge.
use nova10_runtime::sandbox::{
    coding_host::run_confirmed_candidate,
    coding_plan::{bind, ConfirmedRun, RunScope, SnapshotFile},
    coding_report::ExitKind,
    coding_runtime::verify_installed_candidate,
};
use std::io::{Read, Write};
use std::process::ExitCode;

const MAGIC: &[u8] = b"NOVA10_CODING_OWNER_V1\n";
const MAX_PACKET: usize = 70_000;

fn take<'a>(raw: &mut &'a [u8], length: usize) -> Result<&'a [u8], &'static str> {
    if length > raw.len() {
        return Err("PACKET_LENGTH");
    }
    let (value, rest) = raw.split_at(length);
    *raw = rest;
    Ok(value)
}

fn count(raw: &mut &[u8]) -> Result<usize, &'static str> {
    let value: [u8; 4] = take(raw, 4)?.try_into().map_err(|_| "PACKET_LENGTH")?;
    Ok(u32::from_be_bytes(value) as usize)
}

fn field<'a>(raw: &mut &'a [u8], cap: usize) -> Result<&'a [u8], &'static str> {
    let n = count(raw)?;
    if n > cap {
        return Err("PACKET_LIMIT");
    }
    take(raw, n)
}

fn string<'a>(raw: &mut &'a [u8], cap: usize) -> Result<&'a str, &'static str> {
    std::str::from_utf8(field(raw, cap)?).map_err(|_| "PACKET_UTF8")
}

fn hash(s: &str) -> Result<[u8; 32], &'static str> {
    let mut out = [0_u8; 32];
    if s.len() != 64
        || !s
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return Err("PACKET_DIGEST");
    }
    for (index, chunk) in s.as_bytes().chunks_exact(2).enumerate() {
        let pair = std::str::from_utf8(chunk).map_err(|_| "PACKET_DIGEST")?;
        out[index] = u8::from_str_radix(pair, 16).map_err(|_| "PACKET_DIGEST")?;
    }
    Ok(out)
}

struct Packet<'a> {
    scope: RunScope<'a>,
    confirmation: [u8; 32],
    files: Vec<SnapshotFile<'a>>,
}

fn parse(mut raw: &[u8]) -> Result<Packet<'_>, &'static str> {
    if raw.len() > MAX_PACKET || take(&mut raw, MAGIC.len())? != MAGIC {
        return Err("PACKET_MAGIC");
    }
    let conversation = string(&mut raw, 32)?;
    let revision = string(&mut raw, 32)?;
    let manifest_sha256 = string(&mut raw, 64)?;
    let entrypoint = string(&mut raw, 200)?;
    let runtime_sha256 = string(&mut raw, 64)?;
    let adapter_sha256 = string(&mut raw, 64)?;
    let confirmation = hash(string(&mut raw, 64)?)?;
    let n = count(&mut raw)?;
    if !(1..=8).contains(&n) {
        return Err("PACKET_COUNT");
    }
    let mut files = Vec::with_capacity(n);
    for _ in 0..n {
        files.push(SnapshotFile {
            path: string(&mut raw, 200)?,
            source: field(&mut raw, 16_384)?,
        });
    }
    if !raw.is_empty() {
        return Err("PACKET_TRAILING");
    }
    Ok(Packet {
        scope: RunScope {
            conversation,
            revision,
            manifest_sha256,
            entrypoint,
            runtime_sha256,
            adapter_sha256,
        },
        confirmation,
        files,
    })
}

fn invoke(packet: &Packet<'_>) -> Result<(), String> {
    // Digest cannot grant consent on its own; this is the isolated QA
    // transport used only by the authenticated in-process WebUI service.
    let runtime = verify_installed_candidate().map_err(|e| format!("RUNTIME_{e:?}"))?;
    let binding = bind(&packet.scope, &packet.files).map_err(|e| format!("PLAN_{e:?}"))?;
    let mut permit = ConfirmedRun::issue(binding, packet.confirmation, std::time::Instant::now())
        .map_err(|e| format!("CONSENT_{e:?}"))?;
    let report = run_confirmed_candidate(&runtime, &packet.scope, &packet.files, &mut permit)
        .map_err(|e| format!("HOST_{e:?}"))?;
    let (kind, exit) = match report.kind {
        ExitKind::Exit(code) => ("EXIT", i32::from(code)),
        ExitKind::FuelLimit => ("FUEL_LIMIT", -1),
        ExitKind::OutputLimit => ("OUTPUT_LIMIT", -1),
        ExitKind::Trap => ("TRAP", -1),
        ExitKind::EngineError => ("ENGINE_ERROR", -1),
    };
    let mut output = std::io::stdout().lock();
    writeln!(
        output,
        "NOVA10_WASI_REPORT_V1 kind={kind} exit={exit} fuel={} stdout={} stderr={}",
        report.fuel,
        report.stdout.len(),
        report.stderr.len()
    )
    .and_then(|()| output.write_all(&report.stdout))
    .and_then(|()| output.write_all(&report.stderr))
    .and_then(|()| output.flush())
    .map_err(|_| "REPORT_IO".to_owned())
}

pub fn run() -> ExitCode {
    let mut raw = Vec::new();
    let result = std::io::stdin()
        .lock()
        .take((MAX_PACKET + 1) as u64)
        .read_to_end(&mut raw)
        .map_err(|_| "PACKET_IO".to_owned())
        .and_then(|_| parse(&raw).map_err(str::to_owned))
        .and_then(|packet| invoke(&packet));
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("NOVA10_CODING_BRIDGE_REFUSED {error}");
            ExitCode::from(1)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn pack() -> Vec<u8> {
        let mut raw = MAGIC.to_vec();
        let mut push = |field: &[u8]| {
            raw.extend_from_slice(&(field.len() as u32).to_be_bytes());
            raw.extend_from_slice(field);
        };
        for data in [
            "a".repeat(32),
            "b".repeat(32),
            "c".repeat(64),
            "main.py".into(),
            "d".repeat(64),
            "e".repeat(64),
            "f".repeat(64),
        ] {
            push(data.as_bytes());
        }
        raw.extend_from_slice(&1_u32.to_be_bytes());
        for data in [b"main.py".as_slice(), b"print(3)\n"] {
            raw.extend_from_slice(&(data.len() as u32).to_be_bytes());
            raw.extend_from_slice(data);
        }
        raw
    }
    #[test]
    fn exact_packet_and_invalid_trailing_truncated() {
        let raw = pack();
        let result = parse(&raw).unwrap();
        assert_eq!(result.scope.entrypoint, "main.py");
        assert_eq!(result.files[0].source, b"print(3)\n");
        assert_eq!(result.confirmation, [255; 32]);
        assert!(parse(&raw[..raw.len() - 1]).is_err());
        let mut trailing = raw;
        trailing.push(0);
        assert!(parse(&trailing).is_err());
        assert!(parse(&vec![0; MAX_PACKET + 1]).is_err());
    }
}
