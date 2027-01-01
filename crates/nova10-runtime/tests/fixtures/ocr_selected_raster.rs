// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/fixtures/ocr_selected_raster.rs
// Amac: Secilen PDF sayfasinin Windows native byte custody ve sonuc kapisi.
// Modul - Rust Test | BURAK DEV STANDARD
//! Fixed synthetic native QA. No route, user-file permission or product authority.
use super::*;
use nova10_runtime::ocr_native::{recognize_windows, verify_png, VerifiedOcrRuntime};
use std::sync::atomic::AtomicBool;

const SOURCE_SHA: &str = "e2520f9420388b8edd30ea550c334d76a05a029467cfd21621e244e6689b6fc8";
const GUEST_SHA: &str = "7c96be3c769ec23b3130584570d73a4cddcc4ac1f0e8b0049a6e7c59d4e09918";
const INVENTORY_SHA: &str = "d585e9883c47935a106fd1c7e8e8a64d2a9cd94a959fb27f377329778552fedd";
const HEADER: u64 = 91;
const SOURCE: &[u8] = include_bytes!("../../../../tools/ocr-qa/synthetic-selected-pages.pdf");

#[derive(Clone, Copy, PartialEq, Eq)]
enum Mode {
    Cancel,
    Release,
    Reject,
}

fn field(data: &[u8], pos: usize) -> u32 {
    u32::from_be_bytes(data[pos..pos + 4].try_into().unwrap())
}

fn ready_info(header: &[u8], page: u32) -> (u64, String) {
    assert_eq!(header.len(), HEADER as usize);
    assert_eq!(&header[..5], b"N10P1");
    assert_eq!(&header[5..37], &Sha256::digest(SOURCE)[..]);
    assert_eq!(field(header, 37), page);
    assert_eq!(field(header, 41), 3);
    assert_eq!((field(header, 45), field(header, 49)), (2000, 850));
    assert_eq!(u16::from_be_bytes(header[53..55].try_into().unwrap()), 200);
    let size = u64::from(field(header, 55));
    assert!((34..=RASTER_CAP).contains(&size));
    let mut sha = String::with_capacity(64);
    const HEX: &[u8; 16] = b"0123456789abcdef";
    for byte in &header[59..91] {
        sha.push(char::from(HEX[usize::from(byte >> 4)]));
        sha.push(char::from(HEX[usize::from(byte & 15)]));
    }
    (size, sha)
}

fn assert_rejected_stderr(raw: &[u8], exe: &Path) {
    let warning = raw
        .strip_suffix(b"QA_SELECTED_RASTER_REJECTED\r\n")
        .or_else(|| raw.strip_suffix(b"QA_SELECTED_RASTER_REJECTED\n"))
        .expect("QA_SELECTED_REJECTED_MARKER");
    assert!(raster_startup_stderr_ok(warning, exe));
}

#[test]
#[ignore = "explicit exact selected-page Windows native OCR candidate"]
fn fixed_selected_pdf_native_custody() {
    assert_eq!(required("NOVA10_OCR_NATIVE_QA"), "selected-raster-only");
    let parent = PathBuf::from(required("NOVA10_OCR_QA_RASTER_ROOT"));
    assert!(parent.is_absolute());
    assert_eq!(digest(SOURCE), SOURCE_SHA);
    assert_eq!(SOURCE.len(), 18579);
    // First a real native post-render/pre-image cancellation, then a fresh
    // positive release. The actual native ready receipts must agree.
    let cancelled = run_selected(&parent, 2, Mode::Cancel, "cancel");
    assert_eq!(cancelled.len(), HEADER as usize);
    let admitted = run_selected(&parent, 2, Mode::Release, "release");
    let (head, png) = admitted.split_at(HEADER as usize);
    assert_eq!(head, cancelled);
    let (size, png_sha) = ready_info(head, 2);
    assert_eq!(png.len() as u64, size);
    let source = verify_png(png, &png_sha).expect("QA_SELECTED_NATIVE_PNG");
    assert_eq!((source.width, source.height), (2000, 850));
    assert_eq!(png[25], 2);
    assert!(run_selected(&parent, 1, Mode::Reject, "text").is_empty());
    assert!(run_selected(&parent, 4, Mode::Reject, "range").is_empty());

    // Independent existing verified native OCR byte host; separate stage,
    // AppContainer and Job; no OCR on cancelled/rejected results.
    let engine = PathBuf::from(required("NOVA10_OCR_QA_ENGINE"));
    let models = PathBuf::from(required("NOVA10_OCR_QA_MODELS"));
    let engine_sha = required("NOVA10_OCR_QA_ENGINE_SHA256");
    let runtime = VerifiedOcrRuntime::verify(
        bounded(&engine, 64 * 1024 * 1024),
        bounded(&models.join("eng.traineddata"), 16 * 1024 * 1024),
        bounded(&models.join("tur.traineddata"), 16 * 1024 * 1024),
        &engine_sha,
    )
    .unwrap();
    let result = recognize_windows(&runtime, png, &png_sha, &AtomicBool::new(false)).unwrap();
    assert_eq!(result.source, source);
    assert_eq!(result.engine_sha256, engine_sha);
    assert_eq!(
        result.text.lines().collect::<Vec<_>>(),
        [
            "OEM 9807289880",
            "Türkçe: Ön kapı sağ çıtası",
            "İngilizce: FRONT RIGHT DOOR TRIM",
        ]
    );
    // The reusable native host uses an independently retained exact
    // installation payload and fresh protected staging, not the fixture
    // runner's directory or writable source.
    use nova10_runtime::ocr_native::raster::{
        rasterize_windows, RasterSelection, VerifiedRasterRuntime,
    };
    use nova10_runtime::ocr_native::OcrError;
    let installed =
        VerifiedRasterRuntime::verify(&fs::canonicalize(parent.join("runtime")).unwrap()).unwrap();
    assert_eq!(installed.file_count(), 129);
    assert_eq!(installed.renderer_sha256(), PDFIUM_SHA);
    let selection = RasterSelection::new(SOURCE, SOURCE_SHA, 2).unwrap();
    let reused =
        rasterize_windows(&installed, SOURCE, &selection, &AtomicBool::new(false)).unwrap();
    assert_eq!(reused.header, head);
    assert_eq!(reused.png, png);
    assert!(matches!(
        rasterize_windows(&installed, SOURCE, &selection, &AtomicBool::new(true)),
        Err(OcrError::Cancelled)
    ));
    let text = RasterSelection::new(SOURCE, SOURCE_SHA, 1).unwrap();
    assert!(matches!(
        rasterize_windows(&installed, SOURCE, &text, &AtomicBool::new(false)),
        Err(OcrError::Rejected)
    ));
    let range = RasterSelection::new(SOURCE, SOURCE_SHA, 4).unwrap();
    assert!(matches!(
        rasterize_windows(&installed, SOURCE, &range, &AtomicBool::new(false)),
        Err(OcrError::Rejected)
    ));
    println!("QA_OCR_REUSABLE_SELECTED_HOST_PASS");
    write_new(&parent.join("selected-text"), result.text.as_bytes());
    println!("QA_OCR_NATIVE_SELECTED_RASTER_PASS");
}

fn run_selected(parent: &Path, page: u32, mode: Mode, label: &str) -> Vec<u8> {
    let root = parent.join("runtime");
    let input_path = parent.join("selected.pdf");
    assert_eq!(bounded(&input_path, 4 * 1024 * 1024), SOURCE);
    let manifest = bounded(&parent.join("inventory.tsv"), 64 * 1024);
    assert_eq!(digest(&manifest), INVENTORY_SHA);
    let expected: BTreeMap<_, _> = std::str::from_utf8(&manifest)
        .unwrap()
        .lines()
        .map(|line| {
            let (sha, name) = line.split_once('\t').unwrap();
            (name.to_owned(), sha.to_owned())
        })
        .collect();
    assert_eq!(expected.len(), 129);
    assert_eq!(
        expected.get("pypdfium2_raw/pdfium.dll").map(String::as_str),
        Some(PDFIUM_SHA)
    );
    assert_eq!(
        expected.get("selected_raster_guest.py").map(String::as_str),
        Some(GUEST_SHA)
    );
    assert_eq!(raster_inventory(&root), expected);
    let mut request = b"N10R1".to_vec();
    request.extend_from_slice(&page.to_be_bytes());
    request.extend_from_slice(&(SOURCE.len() as u32).to_be_bytes());
    request.extend_from_slice(&Sha256::digest(SOURCE));
    request.extend_from_slice(SOURCE);

    let mut nonce = [0u8; 16];
    getrandom::fill(&mut nonce).unwrap();
    let name = format!(
        "Nova10.SelectedRasterQA.{:032x}",
        u128::from_be_bytes(nonce)
    );
    let profile = AppContainerProfile::create_or_open(&name, &name, &name).unwrap();
    assert!(profile.was_created());
    let mut guard = Profile(Some(profile));
    let profile = guard.0.as_ref().unwrap();
    let sid = profile.sid_string().unwrap();
    let owner = current_user_sid_string().unwrap();
    assert!(sid.starts_with("S-1-15-2-") && owner.starts_with("S-1-"));
    SecurityDescriptor::from_sddl(&format!("D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{owner})"))
        .unwrap()
        .apply_to_tree(parent, true)
        .unwrap();
    SecurityDescriptor::from_sddl(&format!(
        "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{owner})(A;OICI;GRGX;;;{sid})"
    ))
    .unwrap()
    .apply_to_tree(&root, true)
    .unwrap();
    assert_eq!(raster_inventory(&root), expected);

    let (read, write) = anonymous_pipe().unwrap();
    let input = File::from(read);
    let mut writer = File::from(write);
    let stdout = parent.join(format!("{label}-result"));
    let stderr = parent.join(format!("{label}-stderr"));
    let output = File::create_new(&stdout).unwrap();
    let error = File::create_new(&stderr).unwrap();
    let limits = JobLimits::new()
        .kill_on_close(true)
        .active_processes(1)
        .process_memory(256 * 1024 * 1024);
    let job = Job::create(&limits).unwrap();
    assert_eq!(job.limits().unwrap(), limits);
    let exe = root.join("python.exe");
    let mut launch = Launch::new(&exe);
    launch
        .arg("-I")
        .arg("-B")
        .arg("selected_raster_guest.py")
        .app_container(profile)
        .current_dir(&root)
        .env_clear()
        .env("SystemRoot", required("SystemRoot"))
        .env("LOCALAPPDATA", required("LOCALAPPDATA"))
        .stdin(&input)
        .stdout(&output)
        .stderr(&error);
    let suspended = launch.spawn_suspended_in_job(&job).unwrap();
    assert_eq!(
        suspended.process().wait(Some(Duration::ZERO)).unwrap(),
        WaitOutcome::TimedOut
    );
    assert!(suspended.process().is_app_container().unwrap());
    for cap in [
        "internetClient",
        "internetClientServer",
        "privateNetworkClientServer",
    ] {
        assert!(!suspended.process().has_capability(cap).unwrap());
    }
    assert_eq!(
        fs::canonicalize(suspended.process().image_path().unwrap()).unwrap(),
        fs::canonicalize(&exe).unwrap()
    );
    assert!(launch.spawn_suspended_in_job(&job).is_err());
    assert_eq!(job.limits().unwrap(), limits);
    let process = suspended.resume().unwrap();
    drop(launch);
    drop(input);
    let mut pending = Some(std::thread::spawn(move || {
        writer.write_all(&request).unwrap();
        writer.flush().unwrap();
        writer
    }));

    let deadline = Instant::now() + Duration::from_secs(25);
    let mut cap = if mode == Mode::Reject { 0 } else { HEADER };
    let mut released = false;
    loop {
        if Instant::now() >= deadline
            || fs::metadata(&stdout).unwrap().len() > cap
            || fs::metadata(&stderr).unwrap().len() > STDERR_LIMIT
        {
            job.terminate(78).unwrap();
            assert_eq!(
                process.wait(Some(Duration::from_secs(5))).unwrap(),
                WaitOutcome::Signaled
            );
            if let Some(w) = pending.take() {
                let _ = w.join();
            }
            panic!("QA_SELECTED_DEADLINE_OR_OUTPUT_LIMIT");
        }
        if mode != Mode::Reject && !released && fs::metadata(&stdout).unwrap().len() == HEADER {
            let header = bounded(&stdout, HEADER);
            let (size, _) = ready_info(&header, page);
            assert_eq!(
                process.wait(Some(Duration::from_millis(100))).unwrap(),
                WaitOutcome::TimedOut
            );
            assert_eq!(bounded(&stdout, HEADER), header);
            if mode == Mode::Cancel {
                job.terminate(79).unwrap();
                assert_eq!(
                    process.wait(Some(Duration::from_secs(5))).unwrap(),
                    WaitOutcome::Signaled
                );
                break;
            }
            // A fixed header can only be emitted after the complete request
            // has been read, so the bounded writer must already be returning.
            let mut writer = pending.take().unwrap().join().unwrap();
            writer.write_all(b"G").unwrap();
            writer.flush().unwrap();
            drop(writer);
            cap = HEADER + size;
            released = true;
        }
        match process.wait(Some(Duration::from_millis(20))).unwrap() {
            WaitOutcome::Signaled => break,
            WaitOutcome::TimedOut => {}
            WaitOutcome::Abandoned => panic!("QA_SELECTED_WAIT_ABANDONED"),
        }
    }
    let exit = process.exit_code().unwrap();
    assert_eq!(job.limits().unwrap(), limits);
    drop(process);
    drop(job);
    drop(output);
    drop(error);
    if let Some(w) = pending.take() {
        drop(w.join().unwrap());
    }
    guard.0.take().unwrap().delete().unwrap();
    assert_eq!(raster_inventory(&root), expected);
    assert_eq!(bounded(&input_path, 4 * 1024 * 1024), SOURCE);
    let diagnostic = bounded(&stderr, STDERR_LIMIT);
    let raw = bounded(&stdout, cap);
    match mode {
        Mode::Reject => {
            assert_eq!(exit, Some(64));
            assert!(raw.is_empty());
            assert_rejected_stderr(&diagnostic, &exe);
        }
        Mode::Cancel => {
            assert_eq!(exit, Some(79));
            assert_eq!(raw.len() as u64, HEADER);
            assert!(raster_startup_stderr_ok(&diagnostic, &exe));
        }
        Mode::Release => {
            assert!(released);
            assert_eq!(exit, Some(0));
            assert_eq!(raw.len() as u64, cap);
            assert!(raster_startup_stderr_ok(&diagnostic, &exe));
        }
    }
    raw
}
