// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/chat/profile.rs
// Amac: Kullanici secimli salt okunur model tercihi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Versioned bounded model-only profile; no executable or network settings
// Bagimli Oldugu Katman: CLI | Configuration

use super::ollama::valid_model;
use std::{
    fs::{self, File},
    io::Read,
    path::Path,
};

const HEADER: &str = "NOVA10-PROFILE/1";
const MAX_PROFILE_BYTES: usize = 256;

#[derive(Debug, PartialEq, Eq)]
pub enum ProfileError {
    InvalidPath,
    Read,
    InvalidFormat,
    InvalidModel,
}

fn parse(bytes: &[u8]) -> Result<String, ProfileError> {
    if bytes.len() > MAX_PROFILE_BYTES {
        return Err(ProfileError::InvalidFormat);
    }
    let text = std::str::from_utf8(bytes).map_err(|_| ProfileError::InvalidFormat)?;
    let mut lines = text.lines();
    if lines.next() != Some(HEADER) {
        return Err(ProfileError::InvalidFormat);
    }
    let model = lines
        .next()
        .and_then(|line| line.strip_prefix("model="))
        .ok_or(ProfileError::InvalidFormat)?;
    if lines.next().is_some() {
        return Err(ProfileError::InvalidFormat);
    }
    if !valid_model(model) {
        return Err(ProfileError::InvalidModel);
    }
    Ok(model.to_owned())
}

// @dev-id NOVA10-CLI-009
// @purpose Explicit trusted absolute profile path; bounded read only.
// @contract No auto discovery or writes. Not race-free hostile path protection.
pub fn load_model(path: &Path) -> Result<String, ProfileError> {
    if !path.is_absolute() {
        return Err(ProfileError::InvalidPath);
    }
    let metadata = fs::symlink_metadata(path).map_err(|_| ProfileError::Read)?;
    if !metadata.is_file() {
        return Err(ProfileError::InvalidPath);
    }
    let file = File::open(path).map_err(|_| ProfileError::Read)?;
    if !file.metadata().map_err(|_| ProfileError::Read)?.is_file() {
        return Err(ProfileError::InvalidPath);
    }
    let mut bytes = Vec::new();
    file.take((MAX_PROFILE_BYTES + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(|_| ProfileError::Read)?;
    parse(&bytes)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn model_only_profile_supports_lf_and_crlf() {
        for bytes in [
            &b"NOVA10-PROFILE/1\nmodel=qwen2.5:3b\n"[..],
            &b"NOVA10-PROFILE/1\r\nmodel=qwen2.5:3b\r\n"[..],
        ] {
            assert_eq!(parse(bytes).unwrap(), "qwen2.5:3b");
        }
    }

    #[test]
    fn malformed_and_authority_fields_are_rejected() {
        for bytes in [
            &b""[..],
            &b"NOVA10-PROFILE/2\nmodel=a:1\n"[..],
            &b"NOVA10-PROFILE/1\nmodel=a:1\nmodel=b:2\n"[..],
            &b"NOVA10-PROFILE/1\nmodel=a:1\npython=/bin/python\n"[..],
            &b"NOVA10-PROFILE/1\nmodel=a:1\nurl=http://example.org\n"[..],
            &b"NOVA10-PROFILE/1\nmodel=remote:cloud\n"[..],
            &b"NOVA10-PROFILE/1\nmodel=\xff\n"[..],
        ] {
            assert!(parse(bytes).is_err());
        }
        assert!(parse(&vec![b'a'; MAX_PROFILE_BYTES + 1]).is_err());
        assert_eq!(
            load_model(Path::new("relative.conf")),
            Err(ProfileError::InvalidPath)
        );
    }
}
