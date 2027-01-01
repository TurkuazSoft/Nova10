// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/ocr_native/raster.rs
// Amac: Secili PDF raster runtime butunlugu ve sinirli native byte kontrati.
// Modul - Rust | BURAK DEV STANDARD
// Version: 0.1.0
// Aciklama: Exact runtime bytes and bounded selected-page frame.
// Bagimli Oldugu Katman: Native Runtime | SHA-256
//! This runtime is not an authority grant. Only trusted host composition
//! may supply the fixed runtime directory and already admitted PDF bytes.
use super::{digest, verify_png, OcrError as E};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs::{self, File, Metadata},
    io::Read,
    path::Path,
};

pub const RASTER_INVENTORY_SHA: &str =
    "d585e9883c47935a106fd1c7e8e8a64d2a9cd94a959fb27f377329778552fedd";
pub const RENDERER_SHA: &str = "8ce04d95762c702e1ca4ad22dc32cb3fbc196db80d77dfc9b5682059cb127eaa";
const GUEST_SHA: &str = "7c96be3c769ec23b3130584570d73a4cddcc4ac1f0e8b0049a6e7c59d4e09918";
const COUNT: usize = 129;
const MAX_FILE: u64 = 32 * 1024 * 1024;
const MAX_TOTAL: u64 = 64 * 1024 * 1024;
const MAX_PDF: usize = 16 * 1024 * 1024;
const MAX_IMAGE: usize = 8 * 1024 * 1024;
const HEADER: usize = 91;

fn safe_component(name: &str) -> bool {
    let stem = name.split('.').next().unwrap_or("").to_ascii_uppercase();
    let reserved = matches!(stem.as_str(), "CON" | "PRN" | "AUX" | "NUL")
        || ((stem.starts_with("COM") || stem.starts_with("LPT"))
            && stem.len() == 4
            && matches!(stem.as_bytes().last(), Some(b'1'..=b'9')));
    !reserved
        && name.len() <= 128
        && name
            .as_bytes()
            .first()
            .is_some_and(|b| b.is_ascii_alphanumeric() || *b == b'_')
        && !name.ends_with('.')
        && name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._+-".contains(&b))
}

fn plain(m: &Metadata) -> bool {
    if m.file_type().is_symlink() {
        return false;
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if m.file_attributes() & 0x400 != 0 {
            return false;
        }
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        if m.is_file() && m.nlink() != 1 {
            return false;
        }
    }
    m.is_file() || m.is_dir()
}

fn read(path: &Path, cap: u64) -> Result<Vec<u8>, E> {
    let meta = fs::symlink_metadata(path).map_err(|_| E::Stage)?;
    if !meta.is_file() || !plain(&meta) {
        return Err(E::Integrity);
    }
    if meta.len() > cap {
        return Err(E::Limit);
    }
    let file = File::open(path).map_err(|_| E::Stage)?;
    let opened = file.metadata().map_err(|_| E::Stage)?;
    if !opened.is_file() || !plain(&opened) || opened.len() != meta.len() {
        return Err(E::Integrity);
    }
    let mut data = Vec::new();
    file.take(cap + 1)
        .read_to_end(&mut data)
        .map_err(|_| E::Stage)?;
    if data.len() as u64 != meta.len() || data.len() as u64 > cap {
        return Err(E::Integrity);
    }
    Ok(data)
}

fn visit(
    root: &Path,
    prefix: &str,
    files: &mut BTreeMap<String, Vec<u8>>,
    folded: &mut BTreeSet<String>,
    total: &mut u64,
    depth: usize,
) -> Result<(), E> {
    let m = fs::symlink_metadata(root).map_err(|_| E::Stage)?;
    if depth > 10 || !m.is_dir() || !plain(&m) || root.canonicalize().map_err(|_| E::Stage)? != root
    {
        return Err(E::Integrity);
    }
    let before = files.len();
    for entry in fs::read_dir(root).map_err(|_| E::Stage)? {
        let entry = entry.map_err(|_| E::Stage)?;
        let name = entry.file_name().into_string().map_err(|_| E::Integrity)?;
        if !safe_component(&name) {
            return Err(E::Integrity);
        }
        let relative = if prefix.is_empty() {
            name
        } else {
            format!("{prefix}/{name}")
        };
        if relative.len() > 240
            || folded.len() >= 256
            || !folded.insert(relative.to_ascii_lowercase())
        {
            return Err(E::Integrity);
        }
        let path = entry.path();
        let meta = fs::symlink_metadata(&path).map_err(|_| E::Stage)?;
        if !plain(&meta) {
            return Err(E::Integrity);
        }
        if meta.is_dir() {
            visit(&path, &relative, files, folded, total, depth + 1)?;
        } else {
            if files.len() >= COUNT {
                return Err(E::Limit);
            }
            let bytes = read(&path, MAX_FILE.min(MAX_TOTAL - *total))?;
            *total += bytes.len() as u64;
            files.insert(relative, bytes);
        }
    }
    // Reject extra empty directories as well as unexpected files.
    if files.len() == before {
        return Err(E::Integrity);
    }
    Ok(())
}

pub struct VerifiedRasterRuntime {
    files: BTreeMap<String, Vec<u8>>,
}

impl VerifiedRasterRuntime {
    /// Retain exact bytes, never launch from the installed directory.
    /// Root is a trusted composition path rather than a request field.
    pub fn verify(root: &Path) -> Result<Self, E> {
        if !root.is_absolute() {
            return Err(E::Runtime);
        }
        let mut files = BTreeMap::new();
        visit(root, "", &mut files, &mut BTreeSet::new(), &mut 0, 0)?;
        if files.len() != COUNT {
            return Err(E::Runtime);
        }
        let mut inventory = String::new();
        for (name, bytes) in &files {
            inventory.push_str(&format!("{}\t{}\n", digest(bytes), name));
        }
        if digest(inventory.as_bytes()) != RASTER_INVENTORY_SHA
            || files
                .get("pypdfium2_raw/pdfium.dll")
                .map(|x| digest(x))
                .as_deref()
                != Some(RENDERER_SHA)
            || files
                .get("selected_raster_guest.py")
                .map(|x| digest(x))
                .as_deref()
                != Some(GUEST_SHA)
            || !files
                .get("python.exe")
                .is_some_and(|x| x.starts_with(b"MZ"))
        {
            return Err(E::Integrity);
        }
        Ok(Self { files })
    }
    pub fn file_count(&self) -> usize {
        self.files.len()
    }
    pub fn renderer_sha256(&self) -> &'static str {
        RENDERER_SHA
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RasterSelection {
    source_sha256: String,
    page: u32,
}
impl RasterSelection {
    pub fn new(source: &[u8], sha: &str, page: u32) -> Result<Self, E> {
        if source.len() > MAX_PDF || !source.starts_with(b"%PDF-") || !(1..=100).contains(&page) {
            return Err(E::Source);
        }
        if digest(source) != sha {
            return Err(E::Integrity);
        }
        Ok(Self {
            source_sha256: sha.to_owned(),
            page,
        })
    }
    pub fn request(&self, source: &[u8]) -> Result<Vec<u8>, E> {
        Self::new(source, &self.source_sha256, self.page)?;
        let mut request = Vec::with_capacity(45 + source.len());
        request.extend_from_slice(b"N10R1");
        request.extend_from_slice(&self.page.to_be_bytes());
        request.extend_from_slice(&(source.len() as u32).to_be_bytes());
        request.extend_from_slice(&Sha256::digest(source));
        request.extend_from_slice(source);
        Ok(request)
    }
}
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RasterReady {
    pub page: u32,
    pub count: u32,
    pub width: u32,
    pub height: u32,
    pub dpi: u16,
    pub size: usize,
    pub png_sha256: String,
}

fn hex(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut result = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        result.push(char::from(HEX[usize::from(byte >> 4)]));
        result.push(char::from(HEX[usize::from(byte & 15)]));
    }
    result
}
pub fn verify_ready(selection: &RasterSelection, raw: &[u8]) -> Result<RasterReady, E> {
    if raw.len() != HEADER || &raw[..5] != b"N10P1" || hex(&raw[5..37]) != selection.source_sha256 {
        return Err(E::Frame);
    }
    let field = |i: usize| -> Result<u32, E> {
        Ok(u32::from_be_bytes(
            raw[i..i + 4].try_into().map_err(|_| E::Frame)?,
        ))
    };
    let (page, count, width, height) = (field(37)?, field(41)?, field(45)?, field(49)?);
    let dpi = u16::from_be_bytes(raw[53..55].try_into().map_err(|_| E::Frame)?);
    let size = field(55)? as usize;
    if page != selection.page || page > count || count > 100 {
        return Err(E::Integrity);
    }
    if width == 0
        || height == 0
        || width > 4096
        || height > 4096
        || u64::from(width) * u64::from(height) > 2_000_000
        || !(100..=200).contains(&dpi)
        || !(34..=MAX_IMAGE).contains(&size)
    {
        return Err(E::Limit);
    }
    Ok(RasterReady {
        page,
        count,
        width,
        height,
        dpi,
        size,
        png_sha256: hex(&raw[59..91]),
    })
}
pub fn verify_output(ready: &RasterReady, png: &[u8]) -> Result<(), E> {
    if png.len() != ready.size {
        return Err(E::Frame);
    }
    let source = verify_png(png, &ready.png_sha256)?;
    if source.width != ready.width || source.height != ready.height || png[25] != 2 {
        return Err(E::Integrity);
    }
    Ok(())
}

#[cfg(windows)]
mod windows;
#[cfg(windows)]
pub use windows::{rasterize_windows, NativeRasterResult};

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rejects_bad_components_and_ready_frames() {
        for s in [
            "..", ".", "a/b", "a\\b", "CON.txt", "LPT9", "a.", "C:x", " x",
        ] {
            assert!(!safe_component(s));
        }
        assert!(safe_component("pypdfium2-5.16.1.dist-info"));
        let data = b"%PDF-1.7";
        let sel = RasterSelection::new(data, &digest(data), 2).unwrap();
        assert_eq!(sel.request(data).unwrap().len(), 45 + data.len());
        assert_eq!(RasterSelection::new(data, &digest(data), 0), Err(E::Source));
        assert_eq!(verify_ready(&sel, &[0; 91]), Err(E::Frame));
        let mut raw = b"N10P1".to_vec();
        raw.extend_from_slice(&Sha256::digest(data));
        for field in [2u32, 3, 2000, 850] {
            raw.extend_from_slice(&field.to_be_bytes());
        }
        raw.extend_from_slice(&200u16.to_be_bytes());
        raw.extend_from_slice(&50u32.to_be_bytes());
        raw.extend_from_slice(&[0; 32]);
        assert_eq!(verify_ready(&sel, &raw).unwrap().count, 3);
        raw[47] = 255;
        assert_eq!(verify_ready(&sel, &raw), Err(E::Limit));
    }
    #[test]
    #[ignore = "explicit exact renderer archive custody"]
    fn exact_installed_payload() {
        let path = std::path::PathBuf::from(std::env::var("NOVA10_SELECTED_RASTER_ROOT").unwrap());
        let runtime = VerifiedRasterRuntime::verify(&path).unwrap();
        assert_eq!(runtime.file_count(), 129);
        assert_eq!(runtime.renderer_sha256(), RENDERER_SHA);
    }
}
