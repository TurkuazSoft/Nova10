// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/ocr_native.rs
// Amac: Kaynak SHA ve pinli OCR byte host kontrati.
// Modul - Rust | BURAK DEV STANDARD
// Version: 0.1.0
// Aciklama: Pinli byte custody adayi; urun yetkisi yok.
// Bagimli Oldugu Katman: Native Runtime | QA
//! Candidate only. No CLI, HTTP route, document path, or product authority.
//! Only a trusted composition may supply an already verified runtime and
//! explicitly admitted source bytes. A digest is integrity, not permission.

use sha2::{Digest, Sha256};

pub const ENG_SHA: &str = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2";
pub const TUR_SHA: &str = "7393381111e1152420fc4092cb44eef4237580d21b92bf30d7d221aad192c6b7";
const MAX_SOURCE: usize = 8 * 1024 * 1024;
const MAX_PIXELS: u64 = 4_000_000;
const MAX_SIDE: u32 = 4096;
const MAX_TEXT: usize = 8192;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum OcrError {
    Runtime,
    Source,
    Limit,
    Integrity,
    Cancelled,
    Boundary,
    Stage,
    Deadline,
    Rejected,
    Frame,
    Cleanup,
}

pub fn digest(data: &[u8]) -> String {
    format!("{:x}", Sha256::digest(data))
}

/// Own the verified bytes; never reopen a mutable runtime pathname.
/// Engine pin must come from an independently verified trusted archive,
/// not its own manifest or a request. Language pins are compiled in.
pub struct VerifiedOcrRuntime {
    engine: Vec<u8>,
    eng: Vec<u8>,
    tur: Vec<u8>,
    engine_sha256: String,
}

impl VerifiedOcrRuntime {
    pub fn verify(
        engine: Vec<u8>,
        eng: Vec<u8>,
        tur: Vec<u8>,
        trusted_engine_sha: &str,
    ) -> Result<Self, OcrError> {
        if engine.is_empty()
            || engine.len() > 64 * 1024 * 1024
            || eng.len() > 16 * 1024 * 1024
            || tur.len() > 16 * 1024 * 1024
            || !engine.starts_with(b"MZ")
            || digest(&engine) != trusted_engine_sha
            || digest(&eng) != ENG_SHA
            || digest(&tur) != TUR_SHA
        {
            return Err(OcrError::Runtime);
        }
        Ok(Self {
            engine,
            eng,
            tur,
            engine_sha256: trusted_engine_sha.to_owned(),
        })
    }

    pub fn engine_sha256(&self) -> &str {
        &self.engine_sha256
    }
    pub fn payload_bytes(&self) -> usize {
        self.engine.len() + self.eng.len() + self.tur.len()
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PngSource {
    pub sha256: String,
    pub width: u32,
    pub height: u32,
}

fn crc32(data: &[u8]) -> u32 {
    let mut crc = !0u32;
    for &byte in data {
        crc ^= u32::from(byte);
        for _ in 0..8 {
            crc = (crc >> 1) ^ (0xedb88320 & 0u32.wrapping_sub(crc & 1));
        }
    }
    !crc
}

/// Narrow normalized PNG subset: 8-bit gray/RGB, noninterlaced, no
/// compressed ancillary metadata, animation, external format or trailing
/// data. Native decoder remains isolated; this does not decompress input.
// @dev-id NOVA10-OCR-SOURCE-001
// @purpose Reject unapproved or unsupported image bytes before native custody.
// @contract Digest is integrity only; a decoded image is never treated as verified data.
pub fn verify_png(data: &[u8], admitted_sha: &str) -> Result<PngSource, OcrError> {
    if data.len() > MAX_SOURCE {
        return Err(OcrError::Limit);
    }
    if !data.starts_with(b"\x89PNG\r\n\x1a\n") {
        return Err(OcrError::Source);
    }
    let sha256 = digest(data);
    if sha256 != admitted_sha {
        return Err(OcrError::Integrity);
    }
    let mut pos = 8usize;
    let mut dims = None;
    let mut idat = false;
    let mut phys = false;
    let mut chunks = 0usize;
    while pos < data.len() {
        chunks += 1;
        if chunks > 2048 {
            return Err(OcrError::Limit);
        }
        let header = data.get(pos..pos + 8).ok_or(OcrError::Source)?;
        let len =
            u32::from_be_bytes(header[..4].try_into().map_err(|_| OcrError::Source)?) as usize;
        let end = pos
            .checked_add(12)
            .and_then(|p| p.checked_add(len))
            .ok_or(OcrError::Limit)?;
        if end > data.len() {
            return Err(OcrError::Source);
        }
        let kind = &header[4..8];
        let body = &data[pos + 8..end - 4];
        let read_crc = u32::from_be_bytes(
            data[end - 4..end]
                .try_into()
                .map_err(|_| OcrError::Source)?,
        );
        if crc32(&data[pos + 4..end - 4]) != read_crc {
            return Err(OcrError::Source);
        }
        match kind {
            b"IHDR" if pos == 8 && len == 13 => {
                let w = u32::from_be_bytes(body[..4].try_into().map_err(|_| OcrError::Source)?);
                let h = u32::from_be_bytes(body[4..8].try_into().map_err(|_| OcrError::Source)?);
                if w == 0
                    || h == 0
                    || w > MAX_SIDE
                    || h > MAX_SIDE
                    || u64::from(w) * u64::from(h) > MAX_PIXELS
                {
                    return Err(OcrError::Limit);
                }
                if body[8] != 8 || !matches!(body[9], 0 | 2) || body[10..13] != [0, 0, 0] {
                    return Err(OcrError::Source);
                }
                dims = Some((w, h));
            }
            b"pHYs" if dims.is_some() && !idat && !phys && len == 9 && body[8] <= 1 => {
                phys = true;
            }
            b"IDAT" if dims.is_some() && len > 0 => {
                idat = true;
            }
            b"IEND" if idat && len == 0 && end == data.len() => {
                let (width, height) = dims.ok_or(OcrError::Source)?;
                return Ok(PngSource {
                    sha256,
                    width,
                    height,
                });
            }
            _ => return Err(OcrError::Source),
        }
        pos = end;
    }
    Err(OcrError::Source)
}

/// A bounded result is explicitly unverified OCR evidence. Do not turn
/// recognized OEM text into a verified catalog value or a text-layer revision.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct NativeOcrResult {
    pub source: PngSource,
    pub engine_sha256: String,
    pub text: String,
}
pub fn validate_text(raw: &[u8]) -> Result<String, OcrError> {
    if raw.len() > MAX_TEXT {
        return Err(OcrError::Limit);
    }
    let text = std::str::from_utf8(raw).map_err(|_| OcrError::Frame)?;
    if text
        .chars()
        .any(|c| c.is_control() && !matches!(c, '\n' | '\r' | '\t' | '\x0c'))
    {
        return Err(OcrError::Frame);
    }
    Ok(text.to_owned())
}

pub mod raster;

#[cfg(windows)]
mod windows;
#[cfg(windows)]
pub use windows::recognize_windows;

#[cfg(test)]
mod tests {
    use super::*;
    const PNG: &[u8] = include_bytes!("../../../tools/ocr-qa/synthetic-tr-en.png");
    #[test]
    fn exact_source_and_structure() {
        let info = verify_png(PNG, &digest(PNG)).unwrap();
        assert_eq!((info.width, info.height), (2000, 850));
        assert_eq!(verify_png(PNG, &"0".repeat(64)), Err(OcrError::Integrity));
        let mut changed = PNG.to_vec();
        changed[20] ^= 1;
        assert_eq!(
            verify_png(&changed, &digest(&changed)),
            Err(OcrError::Source)
        );
        let mut trailing = PNG.to_vec();
        trailing.push(0);
        assert_eq!(
            verify_png(&trailing, &digest(&trailing)),
            Err(OcrError::Source)
        );
        let mut huge = PNG.to_vec();
        huge[16..20].copy_from_slice(&4097u32.to_be_bytes());
        let crc = crc32(&huge[12..29]);
        huge[29..33].copy_from_slice(&crc.to_be_bytes());
        assert_eq!(verify_png(&huge, &digest(&huge)), Err(OcrError::Limit));
        assert_eq!(
            verify_png(&PNG[..100], &digest(&PNG[..100])),
            Err(OcrError::Source)
        );
    }
    #[test]
    fn runtime_and_result_fail_closed() {
        assert!(matches!(
            VerifiedOcrRuntime::verify(b"MZ".to_vec(), vec![], vec![], &digest(b"MZ")),
            Err(OcrError::Runtime)
        ));
        assert_eq!(
            validate_text("Türkçe\n9807289880".as_bytes()).unwrap(),
            "Türkçe\n9807289880"
        );
        assert_eq!(validate_text(b"\xff"), Err(OcrError::Frame));
        assert_eq!(validate_text(b"\0"), Err(OcrError::Frame));
        assert_eq!(
            validate_text(&vec![b'x'; MAX_TEXT + 1]),
            Err(OcrError::Limit)
        );
        assert_eq!(validate_text(b"").unwrap(), "");
    }
}
