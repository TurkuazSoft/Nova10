// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/pdf_stdio.rs
// Amac: QA-only PDF owner native byte transport ve iptal.
// Modul - Rust | BURAK DEV STANDARD
//! Fixed QA-only CLI bridge. No user paths, command, remote URL or permission
//! grant. Trusted composing UI must authorize exact selected bytes before
//! this invocation, and verify the receipt before storing it.
use nova10_runtime::pdf_native::source_fingerprint;
#[cfg(windows)]
use nova10_runtime::pdf_native::{
    extract_windows, VerifiedPdfRuntime, PDF_INVENTORY_SHA, PDF_MANIFEST_SHA,
};
use std::io::Read;
#[cfg(windows)]
use std::{
    io::Write,
    process::ExitCode,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    },
};

const MAGIC: &[u8] = b"NOVA10_PDF_OWNER_V1\n";
const LIMIT: usize = 16 * 1024 * 1024;
#[cfg(windows)]
const FRAME_LIMIT: usize = 4 * 1024 * 1024;

struct Packet {
    data: Vec<u8>,
    sha256: String,
}

fn parse(mut input: impl Read) -> Result<Packet, &'static str> {
    let mut prefix = [0u8; MAGIC.len()];
    input.read_exact(&mut prefix).map_err(|_| "PACKET_IO")?;
    if prefix != MAGIC {
        return Err("PACKET_MAGIC");
    }
    let mut hash = [0u8; 64];
    input.read_exact(&mut hash).map_err(|_| "PACKET_IO")?;
    if !hash
        .iter()
        .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(b))
    {
        return Err("PACKET_DIGEST");
    }
    let mut n = [0u8; 4];
    input.read_exact(&mut n).map_err(|_| "PACKET_IO")?;
    let n = u32::from_be_bytes(n) as usize;
    if !(5..=LIMIT).contains(&n) {
        return Err("PACKET_LIMIT");
    }
    let mut data = vec![0u8; n];
    input.read_exact(&mut data).map_err(|_| "PACKET_IO")?;
    let sha256 = source_fingerprint(&data).map_err(|_| "PACKET_SOURCE")?;
    if sha256.as_bytes() != hash {
        return Err("PACKET_DIGEST");
    }
    // Any remaining byte belongs to cancellation, not another document.
    Ok(Packet { data, sha256 })
}

#[cfg(windows)]
fn installed_runtime() -> Result<VerifiedPdfRuntime, String> {
    let exe = std::env::current_exe()
        .and_then(std::fs::canonicalize)
        .map_err(|_| "RUNTIME_PATH".to_owned())?;
    let root = exe.parent().ok_or("RUNTIME_PATH".to_owned())?;
    let runtime = root.join("runtime");
    let meta = std::fs::symlink_metadata(&runtime).map_err(|_| "RUNTIME_PATH".to_owned())?;
    use std::os::windows::fs::MetadataExt;
    if !meta.is_dir() || meta.file_type().is_symlink() || meta.file_attributes() & 0x400 != 0 {
        return Err("RUNTIME_PATH".to_owned());
    }
    VerifiedPdfRuntime::verify(&runtime.join("pdf")).map_err(|e| format!("RUNTIME_{e:?}"))
}

#[cfg(windows)]
pub fn status() -> ExitCode {
    match installed_runtime() {
        Ok(runtime) => {
            println!(
                "NOVA10_PDF_RUNTIME_VERIFIED manifest={PDF_MANIFEST_SHA} inventory={PDF_INVENTORY_SHA} files={} admission=false distribution_ready=false",
                runtime.file_count()
            );
            ExitCode::SUCCESS
        }
        Err(error) => {
            eprintln!("NOVA10_PDF_BRIDGE_REFUSED {error}");
            ExitCode::from(1)
        }
    }
}

#[cfg(windows)]
fn invoke(
    runtime: VerifiedPdfRuntime,
    packet: Packet,
    cancel: Arc<AtomicBool>,
) -> Result<(), String> {
    if cancel.load(Ordering::Acquire) {
        return Err("CANCELLED".to_owned());
    }
    let result =
        extract_windows(&runtime, &packet.data, &cancel).map_err(|e| format!("HOST_{e:?}"))?;
    if cancel.load(Ordering::Acquire) {
        return Err("CANCELLED".to_owned());
    }
    if result.source_sha256 != packet.sha256
        || result.frame.is_empty()
        || result.frame.len() > FRAME_LIMIT
    {
        return Err("RECEIPT_FRAME".to_owned());
    }
    let mut output = std::io::stdout().lock();
    writeln!(
        output,
        "NOVA10_PDF_RECEIPT_V1 sha={} length={}",
        result.source_sha256,
        result.frame.len()
    )
    .and_then(|()| output.write_all(&result.frame))
    .and_then(|()| output.flush())
    .map_err(|_| "RECEIPT_IO".to_owned())
}

fn gate(mut input: impl Read) -> Result<(), &'static str> {
    let mut control = [0u8; 1];
    input.read_exact(&mut control).map_err(|_| "CANCELLED")?;
    if control != [b'G'] {
        return Err("CANCELLED");
    }
    Ok(())
}

#[cfg(windows)]
pub fn run() -> ExitCode {
    // Read exactly one source frame; verify runtime and report only the
    // exact source digest. A trusted caller must explicitly send G. EOF,
    // C or any unexpected byte refuses the host launch. This is a transport
    // handshake, not an authentication or authorization credential.
    let prepared = (|| {
        let mut input = std::io::stdin().lock();
        let packet = parse(&mut input).map_err(str::to_owned)?;
        let runtime = installed_runtime()?;
        {
            let mut output = std::io::stdout().lock();
            writeln!(output, "NOVA10_PDF_READY_V1 sha={}", packet.sha256)
                .and_then(|()| output.flush())
                .map_err(|_| "READY_IO".to_owned())?;
        }
        gate(&mut input).map_err(str::to_owned)?;
        Ok((runtime, packet))
    })();
    let result = prepared.and_then(|(runtime, packet)| {
        let cancel = Arc::new(AtomicBool::new(false));
        let watcher = Arc::clone(&cancel);
        std::thread::Builder::new()
            .name("pdf-cancel".to_owned())
            .spawn(move || {
                let mut control = [0u8; 1];
                let _ = std::io::stdin().lock().read(&mut control);
                watcher.store(true, Ordering::Release);
            })
            .map_err(|_| "CANCEL_WATCHER".to_owned())?;
        invoke(runtime, packet, cancel)
    });
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("NOVA10_PDF_BRIDGE_REFUSED {error}");
            ExitCode::from(1)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    fn packet(data: &[u8]) -> Vec<u8> {
        let mut raw = MAGIC.to_vec();
        raw.extend_from_slice(source_fingerprint(data).unwrap().as_bytes());
        raw.extend_from_slice(&(data.len() as u32).to_be_bytes());
        raw.extend_from_slice(data);
        raw
    }

    #[test]
    fn exact_pdf_frame_not_control_stream() {
        let data = b"%PDF-1.4\nfixture";
        let mut raw = packet(data);
        raw.push(b'C');
        let mut reader = Cursor::new(raw);
        let parsed = parse(&mut reader).unwrap();
        assert_eq!(parsed.data, data);
        assert_eq!(parsed.sha256, source_fingerprint(data).unwrap());
        let mut control = [0u8; 1];
        reader.read_exact(&mut control).unwrap();
        assert_eq!(control, [b'C']);
    }

    #[test]
    fn explicit_gate_preserves_cancel_byte() {
        let mut input = Cursor::new(b"GC");
        gate(&mut input).unwrap();
        let mut control = [0u8; 1];
        input.read_exact(&mut control).unwrap();
        assert_eq!(control, [b'C']);
        assert_eq!(gate(b"C".as_slice()), Err("CANCELLED"));
        assert_eq!(gate(b"X".as_slice()), Err("CANCELLED"));
        assert_eq!(gate(b"".as_slice()), Err("CANCELLED"));
    }

    #[test]
    fn invalid_fingerprint_truncation_and_size_denied() {
        let mut raw = packet(b"%PDF-1.4\nfixture");
        raw[MAGIC.len()] = b'G';
        assert!(matches!(parse(raw.as_slice()), Err("PACKET_DIGEST")));
        let mut raw = packet(b"%PDF-1.4\nfixture");
        raw.pop();
        assert!(matches!(parse(raw.as_slice()), Err("PACKET_IO")));
        let mut raw = packet(b"%PDF-1.4\nfixture");
        let offset = MAGIC.len() + 64;
        raw[offset..offset + 4].copy_from_slice(&((LIMIT + 1) as u32).to_be_bytes());
        assert!(matches!(parse(raw.as_slice()), Err("PACKET_LIMIT")));
        let mut raw = packet(b"%PDF-1.4\nfixture");
        *raw.last_mut().unwrap() = b'x';
        assert!(matches!(parse(raw.as_slice()), Err("PACKET_DIGEST")));
    }
}
