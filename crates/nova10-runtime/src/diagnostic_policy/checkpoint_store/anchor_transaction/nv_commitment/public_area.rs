// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/diagnostic_policy/checkpoint_store/anchor_transaction/nv_commitment/public_area.rs
// Amac: TPM NV public area ve enrolled Name dogrulamasi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Canonical TPM wire layout, SHA256 ve kalici Extend aday kontrolu
// Bagimli Oldugu Katman: Runtime | Crypto

//! Pure metadata validation, not device authentication or NV authorization.
//! The expected Name must be pinned independently after enrollment.
//! A matching Name can be reproduced on another TPM or after redefinition.

use sha2::{Digest, Sha256};

const SHA256_ALG: u16 = 0x000b;
const NV_HANDLE_PREFIX: u32 = 0x0100_0000;
const HANDLE_TYPE_MASK: u32 = 0xff00_0000;
const NV_TYPE_MASK: u32 = 0x0000_00f0;
const NV_EXTEND: u32 = 0x0000_0040;
const NV_WRITTEN: u32 = 0x2000_0000;
const NV_ORDERLY: u32 = 0x0400_0000;
const NV_CLEAR_STCLEAR: u32 = 0x0800_0000;
const NV_WRITELOCKED: u32 = 0x0000_0800;
const NV_READLOCKED: u32 = 0x1000_0000;
const NV_RESERVED: u32 = 0x01f0_0300;
const READ_AUTH_MASK: u32 = 0x000f_0000;
const WRITE_AUTH_MASK: u32 = 0x0000_000f;
const DIGEST_SIZE: usize = 32;
const NAME_SIZE: usize = 2 + DIGEST_SIZE;
const MIN_PUBLIC_BYTES: usize = 14;
const MAX_PUBLIC_BYTES: usize = MIN_PUBLIC_BYTES + DIGEST_SIZE;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PublicAreaError {
    InvalidFormat,
    InvalidHandle,
    UnsupportedAlgorithm,
    InvalidAttributes,
    InvalidDataSize,
    NameMismatch,
    EnrollmentMismatch,
}

fn u16_at(bytes: &[u8], offset: usize) -> u16 {
    u16::from_be_bytes([bytes[offset], bytes[offset + 1]])
}

fn u32_at(bytes: &[u8], offset: usize) -> u32 {
    u32::from_be_bytes([
        bytes[offset],
        bytes[offset + 1],
        bytes[offset + 2],
        bytes[offset + 3],
    ])
}

// @dev-id NOVA10-RUNTIME-079
// @purpose Canonical TPM NV public area ve exact enrolled Name karsilastirmasi.
// @reason Handle veya TPM version tek basina index icerigini baglamaz.
// @contract Metadata only; no freshness, identity, policy or reset guarantee.
pub fn verify_public_area(
    public: &[u8],
    reported_name: &[u8],
    expected_name: &[u8; NAME_SIZE],
) -> Result<(), PublicAreaError> {
    if !(MIN_PUBLIC_BYTES..=MAX_PUBLIC_BYTES).contains(&public.len()) {
        return Err(PublicAreaError::InvalidFormat);
    }
    if u32_at(public, 0) & HANDLE_TYPE_MASK != NV_HANDLE_PREFIX {
        return Err(PublicAreaError::InvalidHandle);
    }
    if u16_at(public, 4) != SHA256_ALG {
        return Err(PublicAreaError::UnsupportedAlgorithm);
    }
    let attributes = u32_at(public, 6);
    let forbidden =
        NV_ORDERLY | NV_CLEAR_STCLEAR | NV_WRITELOCKED | NV_READLOCKED | NV_RESERVED;
    if attributes & NV_TYPE_MASK != NV_EXTEND
        || attributes & NV_WRITTEN == 0
        || attributes & forbidden != 0
        || attributes & READ_AUTH_MASK == 0
        || attributes & WRITE_AUTH_MASK == 0
    {
        return Err(PublicAreaError::InvalidAttributes);
    }
    let policy_size = usize::from(u16_at(public, 10));
    if !matches!(policy_size, 0 | DIGEST_SIZE)
        || public.len() != MIN_PUBLIC_BYTES + policy_size
    {
        return Err(PublicAreaError::InvalidFormat);
    }
    if usize::from(u16_at(public, 12 + policy_size)) != DIGEST_SIZE {
        return Err(PublicAreaError::InvalidDataSize);
    }
    let mut computed = [0; NAME_SIZE];
    computed[..2].copy_from_slice(&SHA256_ALG.to_be_bytes());
    computed[2..].copy_from_slice(&Sha256::digest(public));
    if reported_name != computed {
        return Err(PublicAreaError::NameMismatch);
    }
    if expected_name != &computed {
        return Err(PublicAreaError::EnrollmentMismatch);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    // Synthetic metadata, not a recommended provisioning template.
    fn fixture() -> Vec<u8> {
        let mut bytes = Vec::new();
        bytes.extend_from_slice(&0x0100_0001u32.to_be_bytes());
        bytes.extend_from_slice(&SHA256_ALG.to_be_bytes());
        let attributes = NV_WRITTEN | NV_EXTEND | 0x0004_0004;
        bytes.extend_from_slice(&attributes.to_be_bytes());
        bytes.extend_from_slice(&0u16.to_be_bytes());
        bytes.extend_from_slice(&32u16.to_be_bytes());
        bytes
    }

    fn name(public: &[u8]) -> [u8; NAME_SIZE] {
        let mut result = [0; NAME_SIZE];
        result[..2].copy_from_slice(&SHA256_ALG.to_be_bytes());
        result[2..].copy_from_slice(&Sha256::digest(public));
        result
    }

    #[test]
    fn exact_public_area_matches_pinned_name() {
        let public = fixture();
        let pinned = name(&public);
        assert_eq!(verify_public_area(&public, &pinned, &pinned), Ok(()));
        let mut alternate = public.clone();
        alternate[3] ^= 1;
        let alternate_name = name(&alternate);
        assert_eq!(
            verify_public_area(&alternate, &alternate_name, &pinned),
            Err(PublicAreaError::EnrollmentMismatch)
        );
        assert_eq!(
            verify_public_area(&public, &alternate_name, &pinned),
            Err(PublicAreaError::NameMismatch)
        );
    }

    #[test]
    fn volatile_unwritten_locked_or_non_extend_index_is_rejected() {
        for invalid in [
            NV_ORDERLY,
            NV_CLEAR_STCLEAR,
            NV_WRITELOCKED,
            NV_READLOCKED,
            NV_RESERVED,
        ] {
            let mut public = fixture();
            let attributes = u32_at(&public, 6) | invalid;
            public[6..10].copy_from_slice(&attributes.to_be_bytes());
            let pinned = name(&public);
            assert_eq!(
                verify_public_area(&public, &pinned, &pinned),
                Err(PublicAreaError::InvalidAttributes)
            );
        }
        for removed in [NV_WRITTEN, NV_EXTEND, READ_AUTH_MASK, WRITE_AUTH_MASK] {
            let mut public = fixture();
            let attributes = u32_at(&public, 6) & !removed;
            public[6..10].copy_from_slice(&attributes.to_be_bytes());
            let pinned = name(&public);
            assert_eq!(
                verify_public_area(&public, &pinned, &pinned),
                Err(PublicAreaError::InvalidAttributes)
            );
        }
    }

    #[test]
    fn malformed_public_area_never_accepts_a_matching_hash() {
        let public = fixture();
        for end in 0..public.len() {
            let prefix = &public[..end];
            let pinned = name(prefix);
            assert!(verify_public_area(prefix, &pinned, &pinned).is_err());
        }
        let mut trailing = public.clone();
        trailing.push(0);
        let pinned = name(&trailing);
        assert!(verify_public_area(&trailing, &pinned, &pinned).is_err());
        let mut wrong_size = public;
        wrong_size[13] = 16;
        let pinned = name(&wrong_size);
        assert_eq!(
            verify_public_area(&wrong_size, &pinned, &pinned),
            Err(PublicAreaError::InvalidDataSize)
        );
    }
}
