// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/ocr_stdio.rs
// Amac: Pinli native OCR adayina secili PNG byte akisi ve iptal.
// Modul - Rust | BURAK DEV STANDARD
//! Candidate transport only. An owner controller must admit the exact source.
//! Neither a handshake nor the runtime status grants application permissions.
#[cfg(windows)]
use nova10_runtime::ocr_native::{digest, recognize_windows, VerifiedOcrRuntime};
use nova10_runtime::ocr_native::{verify_png, PngSource};
use std::io::Read;
#[cfg(windows)]
use std::{
    fs::{self, File},
    io::Write,
    os::windows::fs::MetadataExt,
    path::Path,
    process::ExitCode,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    },
};

const MAGIC: &[u8] = b"NOVA10_OCR_OWNER_V1\n";
const LIMIT: usize = 8 * 1024 * 1024;
// Independently accepted Foundation 53159244501, artifact 18409772107.
// These pins cannot be chosen by the HTTP caller or installed manifest.
#[cfg(windows)]
const ENGINE: &str = "dab894446102df441dffe186cd2b7abc7bbbda07fb4d77de26cd7cba4fe15c1e";
#[cfg(windows)]
const MANIFEST: &str = "0dd609da0f1f96403175125de1aa28a7264088b300b32f565e62838382765331";

struct Packet {
    data: Vec<u8>,
    info: PngSource,
}

fn parse(mut input: impl Read) -> Result<Packet, &'static str> {
    let mut magic = [0; MAGIC.len()];
    input.read_exact(&mut magic).map_err(|_| "PACKET_IO")?;
    if magic != MAGIC {
        return Err("PACKET_MAGIC");
    }
    let mut hash = [0; 64];
    input.read_exact(&mut hash).map_err(|_| "PACKET_IO")?;
    if !hash
        .iter()
        .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(b))
    {
        return Err("PACKET_DIGEST");
    }
    let mut n = [0; 4];
    input.read_exact(&mut n).map_err(|_| "PACKET_IO")?;
    let n = u32::from_be_bytes(n) as usize;
    if !(8..=LIMIT).contains(&n) {
        return Err("PACKET_LIMIT");
    }
    let mut data = vec![0; n];
    input.read_exact(&mut data).map_err(|_| "PACKET_IO")?;
    let info = verify_png(
        &data,
        std::str::from_utf8(&hash).map_err(|_| "PACKET_DIGEST")?,
    )
    .map_err(|_| "PACKET_SOURCE")?;
    Ok(Packet { data, info })
}

fn gate(mut input: impl Read) -> Result<(), &'static str> {
    let mut control = [0];
    input.read_exact(&mut control).map_err(|_| "CANCELLED")?;
    if control != [b'G'] {
        return Err("CANCELLED");
    }
    Ok(())
}

#[cfg(windows)]
fn plain_dir(path: &Path) -> Result<(), &'static str> {
    let meta = fs::symlink_metadata(path).map_err(|_| "RUNTIME_PATH")?;
    if !meta.is_dir()
        || meta.file_attributes() & 0x400 != 0
        || fs::canonicalize(path).map_err(|_| "RUNTIME_PATH")? != path
    {
        return Err("RUNTIME_PATH");
    }
    Ok(())
}

#[cfg(windows)]
fn read_pin(path: &Path, max: u64) -> Result<Vec<u8>, &'static str> {
    let m = fs::symlink_metadata(path).map_err(|_| "RUNTIME_PATH")?;
    if !m.is_file()
        || m.file_attributes() & 0x400 != 0
        || m.len() > max
        || fs::canonicalize(path).map_err(|_| "RUNTIME_PATH")? != path
    {
        return Err("RUNTIME_PATH");
    }
    let f = File::open(path).map_err(|_| "RUNTIME_PATH")?;
    let opened = f.metadata().map_err(|_| "RUNTIME_PATH")?;
    if !opened.is_file() || opened.file_attributes() & 0x400 != 0 || opened.len() != m.len() {
        return Err("RUNTIME_PATH");
    }
    let mut bytes = Vec::new();
    f.take(max + 1)
        .read_to_end(&mut bytes)
        .map_err(|_| "RUNTIME_IO")?;
    if bytes.len() as u64 != m.len() {
        return Err("RUNTIME_IO");
    }
    Ok(bytes)
}

#[cfg(windows)]
fn installed_runtime() -> Result<VerifiedOcrRuntime, &'static str> {
    let exe = fs::canonicalize(std::env::current_exe().map_err(|_| "RUNTIME_PATH")?)
        .map_err(|_| "RUNTIME_PATH")?;
    let root = exe.parent().ok_or("RUNTIME_PATH")?.join("runtime");
    plain_dir(&root)?;
    let runtime = root.join("ocr");
    plain_dir(&runtime)?;
    let data = runtime.join("tessdata");
    plain_dir(&data)?;
    let manifest = read_pin(&runtime.join("runtime-manifest.json"), 64 * 1024)?;
    if digest(&manifest) != MANIFEST {
        return Err("RUNTIME_MANIFEST");
    }
    VerifiedOcrRuntime::verify(
        read_pin(&runtime.join("tesseract.exe"), 64 * 1024 * 1024)?,
        read_pin(&data.join("eng.traineddata"), 16 * 1024 * 1024)?,
        read_pin(&data.join("tur.traineddata"), 16 * 1024 * 1024)?,
        ENGINE,
    )
    .map_err(|_| "RUNTIME_INTEGRITY")
}

#[cfg(windows)]
pub fn status() -> ExitCode {
    match installed_runtime() {
        Ok(_) => {
            println!("NOVA10_OCR_RUNTIME_VERIFIED engine={ENGINE} manifest={MANIFEST} admission=false distribution_ready=false");
            ExitCode::SUCCESS
        }
        Err(code) => {
            eprintln!("NOVA10_OCR_BRIDGE_REFUSED {code}");
            ExitCode::from(1)
        }
    }
}

#[cfg(windows)]
pub fn run() -> ExitCode {
    let prepared = (|| {
        let mut input = std::io::stdin().lock();
        let packet = parse(&mut input)?;
        let runtime = installed_runtime()?;
        {
            let mut output = std::io::stdout().lock();
            writeln!(output, "NOVA10_OCR_READY_V1 sha={}", packet.info.sha256)
                .and_then(|()| output.flush())
                .map_err(|_| "READY_IO")?;
        }
        gate(&mut input)?;
        Ok((runtime, packet))
    })();
    let result = prepared.and_then(|(runtime, packet)| {
        let cancel = Arc::new(AtomicBool::new(false));
        let watcher = Arc::clone(&cancel);
        std::thread::Builder::new()
            .name("ocr-cancel".to_owned())
            .spawn(move || {
                let mut control = [0];
                let _ = std::io::stdin().lock().read(&mut control);
                watcher.store(true, Ordering::Release);
            })
            .map_err(|_| "CANCEL_WATCHER")?;
        let result = recognize_windows(&runtime, &packet.data, &packet.info.sha256, &cancel)
            .map_err(|_| "HOST_REJECTED")?;
        if cancel.load(Ordering::Acquire)
            || result.source != packet.info
            || result.engine_sha256 != ENGINE
            || result.text.len() > 8192
        {
            return Err("RECEIPT_BINDING");
        }
        let mut output = std::io::stdout().lock();
        writeln!(
            output,
            "NOVA10_OCR_RECEIPT_V1 sha={} engine={} width={} height={} length={}",
            result.source.sha256,
            result.engine_sha256,
            result.source.width,
            result.source.height,
            result.text.len()
        )
        .and_then(|()| output.write_all(result.text.as_bytes()))
        .and_then(|()| output.flush())
        .map_err(|_| "RECEIPT_IO")
    });
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(code) => {
            eprintln!("NOVA10_OCR_BRIDGE_REFUSED {code}");
            ExitCode::from(1)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use nova10_runtime::ocr_native::digest;
    const PNG: &[u8] = include_bytes!("../../../tools/ocr-qa/synthetic-tr-en.png");
    fn packet() -> Vec<u8> {
        let mut raw = MAGIC.to_vec();
        raw.extend_from_slice(digest(PNG).as_bytes());
        raw.extend_from_slice(&(PNG.len() as u32).to_be_bytes());
        raw.extend_from_slice(PNG);
        raw
    }
    #[test]
    fn accepts_only_exact_source_and_separate_control() {
        let mut raw = packet();
        raw.extend_from_slice(b"GC");
        let mut reader = std::io::Cursor::new(raw);
        let p = parse(&mut reader).unwrap();
        assert_eq!(p.data, PNG);
        assert_eq!(p.info.sha256, digest(PNG));
        assert_eq!((p.info.width, p.info.height), (2000, 850));
        gate(&mut reader).unwrap();
        let mut control = [0];
        reader.read_exact(&mut control).unwrap();
        assert_eq!(control, [b'C']);
    }
    #[test]
    fn wrong_source_and_denied_gate() {
        let mut raw = packet();
        *raw.last_mut().unwrap() ^= 1;
        assert!(matches!(parse(raw.as_slice()), Err("PACKET_SOURCE")));
        let mut raw = packet();
        raw.pop();
        assert!(matches!(parse(raw.as_slice()), Err("PACKET_IO")));
        let mut raw = packet();
        raw[MAGIC.len() + 64..MAGIC.len() + 68]
            .copy_from_slice(&((LIMIT + 1) as u32).to_be_bytes());
        assert!(matches!(parse(raw.as_slice()), Err("PACKET_LIMIT")));
        for control in [b"C".as_slice(), b"X".as_slice(), b"".as_slice()] {
            assert_eq!(gate(control), Err("CANCELLED"));
        }
    }
}
