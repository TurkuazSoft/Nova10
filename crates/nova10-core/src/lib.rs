// Dosya Yolu: REPO_ROOT/crates/nova10-core/src/lib.rs
// Amac: Typed request identifier ve hata kontrati
// Modul - Rust
// Version: 0.1.1
// Aciklama: Typed request identifier ve hata kontrati
// Bagimli Oldugu Katman: Core

use std::{error::Error, fmt};

pub const PROTOCOL_VERSION: u16 = 1;
pub const MAX_FRAME_BYTES: usize = 65_536;
const MAX_ID_BYTES: usize = 64;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ContractError {
    InvalidRequestId,
}

impl fmt::Display for ContractError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("invalid request identifier")
    }
}

impl Error for ContractError {}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct RequestId(String);

impl RequestId {
    // @dev-id NOVA10-CORE-001
    // @purpose Istek kimligini sinirli ASCII alanda dogrular.
    // @reason Belirsiz veya kontrol karakterli kimlikleri engeller.
    // @contract Kimlik tek basina yetki kaniti degildir.
    pub fn parse(value: &str) -> Result<Self, ContractError> {
        if value.is_empty()
            || value.len() > MAX_ID_BYTES
            || !value
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
        {
            return Err(ContractError::InvalidRequestId);
        }
        Ok(Self(value.to_owned()))
    }

    pub fn as_str(&self) -> &str {
        &self.0
    }
}

/// Lowercase hexadecimal encoding for bounded protocol fields.
pub fn lower_hex(bytes: &[u8]) -> String {
    const DIGITS: &[u8; 16] = b"0123456789abcdef";
    let mut result = String::with_capacity(bytes.len().saturating_mul(2));
    for &byte in bytes {
        result.push(char::from(DIGITS[usize::from(byte >> 4)]));
        result.push(char::from(DIGITS[usize::from(byte & 0x0f)]));
    }
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lower_hex_preserves_leading_zero_and_case() {
        assert_eq!(lower_hex(&[0, 1, 15, 16, 128, 255]), "00010f1080ff");
        assert_eq!(lower_hex(&[]), "");
    }

    #[test]
    fn valid_id_round_trip() {
        assert_eq!(RequestId::parse("req-01_A").unwrap().as_str(), "req-01_A");
    }

    #[test]
    fn rejects_invalid_ids() {
        for value in ["", "a b", "../a", "a\n", "é"] {
            assert_eq!(
                RequestId::parse(value),
                Err(ContractError::InvalidRequestId)
            );
        }
    }

    #[test]
    fn bounds_id_length() {
        assert!(RequestId::parse(&"a".repeat(64)).is_ok());
        assert!(RequestId::parse(&"a".repeat(65)).is_err());
    }
}
