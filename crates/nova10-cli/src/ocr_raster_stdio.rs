// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/ocr_raster_stdio.rs
// Amac: Secili taranmis PDF sayfasinin fixed native CLI byte transportu.
// Modul - Rust | BURAK DEV STANDARD
// Version: 0.1.0
// Aciklama: Internal candidate transport; no owner or user permission grant.
// Bagimli Oldugu Katman: Native OCR Runtime
#[cfg(windows)]
use nova10_runtime::ocr_native::raster::{
    rasterize_windows, VerifiedRasterRuntime, RASTER_INVENTORY_SHA, RENDERER_SHA,
};
use nova10_runtime::ocr_native::{digest, raster::RasterSelection};
use std::io::Read;
#[cfg(windows)]
use std::{
    fs,
    io::Write,
    process::ExitCode,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    },
};

struct Packet {
    data: Vec<u8>,
    sha: String,
    selection: RasterSelection,
}

fn parse(mut input: impl Read) -> Result<Packet, &'static str> {
    let mut header = [0; 45];
    input.read_exact(&mut header).map_err(|_| "PACKET_IO")?;
    if &header[..5] != b"N10R1" {
        return Err("PACKET_MAGIC");
    }
    let page = u32::from_be_bytes(header[5..9].try_into().map_err(|_| "PACKET_IO")?);
    let size = u32::from_be_bytes(header[9..13].try_into().map_err(|_| "PACKET_IO")?) as usize;
    if !(5..=16 * 1024 * 1024).contains(&size) || !(1..=100).contains(&page) {
        return Err("PACKET_LIMIT");
    }
    let mut data = vec![0; size];
    input.read_exact(&mut data).map_err(|_| "PACKET_IO")?;
    let sha = digest(&data);
    let selection = RasterSelection::new(&data, &sha, page).map_err(|_| "PACKET_SOURCE")?;
    let expected = selection.request(&data).map_err(|_| "PACKET_SOURCE")?;
    if expected[..45] != header {
        return Err("PACKET_SOURCE");
    }
    Ok(Packet {
        data,
        sha,
        selection,
    })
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
fn installed_runtime() -> Result<VerifiedRasterRuntime, &'static str> {
    let exe = fs::canonicalize(std::env::current_exe().map_err(|_| "RUNTIME_PATH")?)
        .map_err(|_| "RUNTIME_PATH")?;
    let root = exe
        .parent()
        .ok_or("RUNTIME_PATH")?
        .join("runtime")
        .join("ocr-raster");
    // VerifiedRasterRuntime checks the canonical directory and all exact
    // nested files. No caller provided runtime path or executable.
    VerifiedRasterRuntime::verify(&root).map_err(|_| "RUNTIME_INTEGRITY")
}
#[cfg(windows)]
pub fn status() -> ExitCode {
    match installed_runtime() {
        Ok(_) => {
            println!("NOVA10_RASTER_RUNTIME_VERIFIED renderer={RENDERER_SHA} inventory={RASTER_INVENTORY_SHA} files=129 admission=false distribution_ready=false");
            ExitCode::SUCCESS
        }
        Err(code) => {
            eprintln!("NOVA10_RASTER_BRIDGE_REFUSED {code}");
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
            writeln!(output, "NOVA10_RASTER_READY_V1 sha={}", packet.sha)
                .and_then(|()| output.flush())
                .map_err(|_| "READY_IO")?;
        }
        gate(&mut input)?;
        Ok((packet, runtime))
    })();
    let result = prepared.and_then(|(packet, runtime)| {
        let cancel = Arc::new(AtomicBool::new(false));
        let watcher = Arc::clone(&cancel);
        std::thread::Builder::new()
            .name("raster-cancel".to_owned())
            .spawn(move || {
                let mut control = [0];
                let _ = std::io::stdin().lock().read(&mut control);
                watcher.store(true, Ordering::Release);
            })
            .map_err(|_| "CANCEL_WATCHER")?;
        let result = rasterize_windows(&runtime, &packet.data, &packet.selection, &cancel)
            .map_err(|_| "HOST_REJECTED")?;
        if cancel.load(Ordering::Acquire) {
            return Err("CANCELLED");
        }
        let mut output = std::io::stdout().lock();
        output
            .write_all(&result.header)
            .and_then(|()| output.write_all(&result.png))
            .and_then(|()| output.flush())
            .map_err(|_| "RECEIPT_IO")
    });
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(code) => {
            eprintln!("NOVA10_RASTER_BRIDGE_REFUSED {code}");
            ExitCode::from(1)
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    const PDF: &[u8] = include_bytes!("../../../tools/ocr-qa/synthetic-selected-pages.pdf");
    #[test]
    fn exact_selected_packet_and_distinct_gate() {
        let selection = RasterSelection::new(PDF, &digest(PDF), 2).unwrap();
        let mut raw = selection.request(PDF).unwrap();
        raw.extend_from_slice(b"GC");
        let mut cursor = std::io::Cursor::new(raw);
        let packet = parse(&mut cursor).unwrap();
        assert_eq!(packet.data, PDF);
        assert_eq!(packet.sha, digest(PDF));
        assert_eq!(packet.selection, selection);
        gate(&mut cursor).unwrap();
        let mut control = [0];
        cursor.read_exact(&mut control).unwrap();
        assert_eq!(control, [b'C']);
    }
    #[test]
    fn altered_source_or_limit_refused() {
        let mut raw = RasterSelection::new(PDF, &digest(PDF), 2)
            .unwrap()
            .request(PDF)
            .unwrap();
        *raw.last_mut().unwrap() ^= 1;
        assert!(matches!(parse(raw.as_slice()), Err("PACKET_SOURCE")));
        raw[9..13].copy_from_slice(&u32::MAX.to_be_bytes());
        assert!(matches!(parse(raw.as_slice()), Err("PACKET_LIMIT")));
        assert_eq!(gate(b"C".as_slice()), Err("CANCELLED"));
        assert_eq!(gate(b"".as_slice()), Err("CANCELLED"));
    }
}
