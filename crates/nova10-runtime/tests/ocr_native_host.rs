// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/ocr_native_host.rs
// Amac: Ayni native hostta iki farkli kaynak kimligi ve iptal kaniti.
// Modul - Rust Test | BURAK DEV STANDARD
// Version: 0.1.0
// Aciklama: Pinli byte custody adayi; urun yetkisi yok.
// Bagimli Oldugu Katman: Native Runtime | QA
#![cfg(all(windows, feature = "ocr-native-qa"))]

use nova10_runtime::ocr_native::{digest, recognize_windows, OcrError, VerifiedOcrRuntime};
use std::{env, fs, path::PathBuf, sync::atomic::AtomicBool};
const ORIGINAL: &[u8] = include_bytes!("../../../tools/ocr-qa/synthetic-tr-en.png");
fn required(key: &str) -> String {
    env::var(key).expect("exact fixed harness field")
}

fn chunk(kind: &[u8; 4], body: &[u8], out: &mut Vec<u8>) {
    out.extend_from_slice(&(body.len() as u32).to_be_bytes());
    out.extend_from_slice(kind);
    out.extend_from_slice(body);
    let mut crc = !0u32;
    for &byte in kind.iter().chain(body) {
        crc ^= u32::from(byte);
        for _ in 0..8 {
            crc = (crc >> 1) ^ (0xedb88320 & 0u32.wrapping_sub(crc & 1));
        }
    }
    out.extend_from_slice(&(!crc).to_be_bytes());
}

/// A second legitimate PNG, same pixels but a different IDAT chunk layout.
/// This test cannot pass by hardcoding the original fixture digest.
fn split_idat() -> Vec<u8> {
    let size = u32::from_be_bytes(ORIGINAL[33..37].try_into().unwrap()) as usize;
    assert_eq!(&ORIGINAL[37..41], b"IDAT");
    let body = &ORIGINAL[41..41 + size];
    let mut out = ORIGINAL[..33].to_vec();
    chunk(b"IDAT", &body[..size / 2], &mut out);
    chunk(b"IDAT", &body[size / 2..], &mut out);
    out.extend_from_slice(&ORIGINAL[45 + size..]);
    assert_ne!(digest(&out), digest(ORIGINAL));
    out
}

#[test]
#[ignore = "explicit exact archive-bound native host QA only"]
fn verified_png_host_source_binding() {
    assert_eq!(required("NOVA10_OCR_NATIVE_QA"), "verified-host-only");
    let exe = PathBuf::from(required("NOVA10_OCR_QA_ENGINE"));
    let models = PathBuf::from(required("NOVA10_OCR_QA_MODELS"));
    let engine = fs::read(exe).unwrap();
    let eng = fs::read(models.join("eng.traineddata")).unwrap();
    let tur = fs::read(models.join("tur.traineddata")).unwrap();
    let engine_sha = required("NOVA10_OCR_QA_ENGINE_SHA256");
    let runtime = VerifiedOcrRuntime::verify(engine, eng, tur, &engine_sha).unwrap();
    let clear = AtomicBool::new(false);
    let cancelled = AtomicBool::new(true);
    let second = split_idat();
    assert_eq!(
        recognize_windows(&runtime, &second, &digest(ORIGINAL), &clear),
        Err(OcrError::Integrity)
    );
    assert_eq!(
        recognize_windows(&runtime, ORIGINAL, &digest(ORIGINAL), &cancelled),
        Err(OcrError::Cancelled)
    );
    let a = recognize_windows(&runtime, ORIGINAL, &digest(ORIGINAL), &clear).unwrap();
    let b = recognize_windows(&runtime, &second, &digest(&second), &clear).unwrap();
    assert_eq!(a.source.sha256, digest(ORIGINAL));
    assert_eq!(b.source.sha256, digest(&second));
    assert_eq!(a.engine_sha256, engine_sha);
    assert_eq!(b.engine_sha256, engine_sha);
    assert_eq!(a.text, b.text);
    for text in [
        "OEM 9807289880",
        "Türkçe: Ön kapı sağ çıtası",
        "İngilizce: FRONT RIGHT DOOR TRIM",
    ] {
        assert!(a.text.contains(text), "QA_OCR_HOST_TEXT");
    }
    println!("QA_OCR_VERIFIED_PNG_HOST_PASS");
}
