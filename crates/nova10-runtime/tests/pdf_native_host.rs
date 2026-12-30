// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/pdf_native_host.rs
// Amac: Exact portable PDF adayindan native host ve gercek sentetik belge.
// Modul - Rust Test | BURAK DEV STANDARD
#![cfg(all(windows, feature = "pdf-native-qa"))]

use nova10_runtime::pdf_native::{extract_windows, PdfNativeError, VerifiedPdfRuntime};
use sha2::{Digest, Sha256};
use std::{fs, io::Write, path::PathBuf, sync::atomic::AtomicBool};

fn fingerprint(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

#[test]
#[ignore = "only explicit fixed synthetic PDF runtime QA"]
fn exact_runtime_pdf_native_host() {
    assert_eq!(std::env::var("NOVA10_PDF_HOST_QA").unwrap(), "fixed-only");
    let root = PathBuf::from(std::env::var("NOVA10_PDF_HOST_QA_ROOT").unwrap());
    let runtime_root = root.join("pdf");
    let runtime = VerifiedPdfRuntime::verify(&runtime_root).unwrap();
    assert_eq!(runtime.file_count(), 41);
    let active = AtomicBool::new(false);
    let cancelled = AtomicBool::new(true);
    for (name, expected) in [
        (
            "catalog",
            "f2c5aadf2b53ee2a80758bc79982eaf4bc3b7b43340dfefded425103d205172b",
        ),
        (
            "blank",
            "869c30cf9763a2dd9586996bb03d235686da0eb6e47997f9554859e36750c25b",
        ),
    ] {
        let source = fs::read(root.join(format!("{name}.pdf"))).unwrap();
        assert_eq!(fingerprint(&source), expected);
        assert!(matches!(
            extract_windows(&runtime, &source, &cancelled),
            Err(PdfNativeError::Cancelled)
        ));
        let result = extract_windows(&runtime, &source, &active).expect("fixed native PDF");
        assert_eq!(result.source_sha256, expected);
        assert!(!result.frame.is_empty() && result.frame.len() <= 4 * 1024 * 1024);
        fs::File::create_new(root.join(format!("{name}.json")))
            .unwrap()
            .write_all(&result.frame)
            .unwrap();
        assert_eq!(
            fingerprint(&fs::read(root.join(format!("{name}.pdf"))).unwrap()),
            expected
        );
    }
    let invalid = b"%PDF-1.4\ninvalid";
    assert_eq!(
        fingerprint(invalid),
        "d6d32c0b3c9b46baeeaf312a76e7c54f079f2ebb9991222f6d254c198426209e"
    );
    assert!(matches!(
        extract_windows(&runtime, invalid, &active),
        Err(PdfNativeError::ParserRejected)
    ));
    assert!(matches!(
        extract_windows(&runtime, b"x", &active),
        Err(PdfNativeError::Source)
    ));
    assert!(VerifiedPdfRuntime::verify(&runtime_root).is_ok());
    println!("PDF_NATIVE_HOST_FIXED_PASS");
}
