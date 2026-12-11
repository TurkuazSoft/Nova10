// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/diagnostic_policy/checkpoint_store/anchor_transaction/nv_commitment/nv_attestation.rs
// Amac: TPM NV Certify imzali icerik adayinin sinirli dogrulamasi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Challenge, signer, NV Name ve tam digest eslesmesi
// Bagimli Oldugu Katman: Runtime | Crypto

//! Structural verification of unsigned TPMS_ATTEST bytes only.
//! A matching payload is not authentication. Signature verification, trusted
//! key enrollment, entropy, freshness across requests and device custody
//! remain separate requirements. Never convert this result to Observation.

use super::DIGEST_BYTES;

pub mod signature;

const TPM_GENERATED_VALUE: [u8; 4] = 0xff54_4347u32.to_be_bytes();
const ATTEST_NV: [u8; 2] = 0x8014u16.to_be_bytes();
const SHA256_ALG: [u8; 2] = 0x000bu16.to_be_bytes();
const NAME_BYTES: usize = 2 + DIGEST_BYTES;
const CLOCK_PREFIX_BYTES: usize = 8 + 4 + 4;
const FIRMWARE_BYTES: usize = 8;
const ATTEST_BYTES: usize = 4
    + 2
    + 2
    + NAME_BYTES
    + 2
    + DIGEST_BYTES
    + CLOCK_PREFIX_BYTES
    + 1
    + FIRMWARE_BYTES
    + 2
    + NAME_BYTES
    + 2
    + 2
    + DIGEST_BYTES;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PayloadError {
    InvalidChallenge,
    InvalidName,
    InvalidFormat,
    WrongType,
    WrongSigner,
    WrongChallenge,
    UnsafeClock,
    WrongIndex,
    PartialContents,
    DigestMismatch,
}

fn valid_name(name: &[u8; NAME_BYTES]) -> bool {
    name.starts_with(&SHA256_ALG) && name[2..].iter().any(|&byte| byte != 0)
}

/// Single-use local expectation, not a cryptographic proof or a nonce source.
/// Trusted host must supply a fresh unpredictable challenge for every request.
pub struct Challenge {
    nonce: [u8; DIGEST_BYTES],
    signer: [u8; NAME_BYTES],
    index: [u8; NAME_BYTES],
    digest: [u8; DIGEST_BYTES],
}

impl Challenge {
    // @dev-id NOVA10-RUNTIME-080
    // @purpose Trusted nonce, signer ve index beklentisini tek istege baglar.
    // @contract Independent pinned names and CSPRNG nonce are caller requirements.
    pub fn from_trusted_parts(
        nonce: [u8; DIGEST_BYTES],
        signer: [u8; NAME_BYTES],
        index: [u8; NAME_BYTES],
        digest: [u8; DIGEST_BYTES],
    ) -> Result<Self, PayloadError> {
        if nonce == [0; DIGEST_BYTES] {
            return Err(PayloadError::InvalidChallenge);
        }
        if !valid_name(&signer) || !valid_name(&index) {
            return Err(PayloadError::InvalidName);
        }
        Ok(Self {
            nonce,
            signer,
            index,
            digest,
        })
    }

    pub fn nonce(&self) -> [u8; DIGEST_BYTES] {
        self.nonce
    }

    // @dev-id NOVA10-RUNTIME-081
    // @purpose NV Certify icerigini exact nonce, signer, index ve digest ile denetler.
    // @reason Replay veya partial NV okuma dogru kayit gibi kabul edilmemeli.
    // @contract Consumes challenge on every attempt; structural match only.
    pub fn check_unsigned_payload(self, payload: &[u8]) -> Result<(), PayloadError> {
        if payload.len() != ATTEST_BYTES {
            return Err(PayloadError::InvalidFormat);
        }
        let mut body = payload;
        if take(&mut body, 4)? != TPM_GENERATED_VALUE || take(&mut body, 2)? != ATTEST_NV {
            return Err(PayloadError::WrongType);
        }
        if sized(&mut body, NAME_BYTES)? != self.signer {
            return Err(PayloadError::WrongSigner);
        }
        if sized(&mut body, DIGEST_BYTES)? != self.nonce {
            return Err(PayloadError::WrongChallenge);
        }
        take(&mut body, CLOCK_PREFIX_BYTES)?;
        if take(&mut body, 1)? != [1] {
            return Err(PayloadError::UnsafeClock);
        }
        take(&mut body, FIRMWARE_BYTES)?;
        if sized(&mut body, NAME_BYTES)? != self.index {
            return Err(PayloadError::WrongIndex);
        }
        if take(&mut body, 2)? != [0, 0] {
            return Err(PayloadError::PartialContents);
        }
        if sized(&mut body, DIGEST_BYTES)? != self.digest {
            return Err(PayloadError::DigestMismatch);
        }
        if !body.is_empty() {
            return Err(PayloadError::InvalidFormat);
        }
        Ok(())
    }
}

fn take<'a>(bytes: &mut &'a [u8], length: usize) -> Result<&'a [u8], PayloadError> {
    if bytes.len() < length {
        return Err(PayloadError::InvalidFormat);
    }
    let (prefix, rest) = bytes.split_at(length);
    *bytes = rest;
    Ok(prefix)
}

fn sized<'a>(bytes: &mut &'a [u8], expected: usize) -> Result<&'a [u8], PayloadError> {
    let length = take(bytes, 2)?;
    if usize::from(u16::from_be_bytes([length[0], length[1]])) != expected {
        return Err(PayloadError::InvalidFormat);
    }
    take(bytes, expected)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn name(value: u8) -> [u8; NAME_BYTES] {
        let mut name = [value; NAME_BYTES];
        name[..2].copy_from_slice(&SHA256_ALG);
        name
    }

    fn challenge() -> Challenge {
        Challenge::from_trusted_parts([1; DIGEST_BYTES], name(2), name(3), [4; DIGEST_BYTES])
            .unwrap()
    }

    fn fixture() -> Vec<u8> {
        let mut bytes = Vec::new();
        bytes.extend_from_slice(&TPM_GENERATED_VALUE);
        bytes.extend_from_slice(&ATTEST_NV);
        bytes.extend_from_slice(&34u16.to_be_bytes());
        bytes.extend_from_slice(&name(2));
        bytes.extend_from_slice(&32u16.to_be_bytes());
        bytes.extend_from_slice(&[1; DIGEST_BYTES]);
        bytes.extend_from_slice(&[0; CLOCK_PREFIX_BYTES]);
        bytes.push(1);
        bytes.extend_from_slice(&[0; FIRMWARE_BYTES]);
        bytes.extend_from_slice(&34u16.to_be_bytes());
        bytes.extend_from_slice(&name(3));
        bytes.extend_from_slice(&0u16.to_be_bytes());
        bytes.extend_from_slice(&32u16.to_be_bytes());
        bytes.extend_from_slice(&[4; DIGEST_BYTES]);
        bytes
    }

    #[test]
    fn exact_unsigned_payload_matches_but_is_not_authenticated() {
        let payload = fixture();
        assert_eq!(payload.len(), ATTEST_BYTES);
        assert_eq!(challenge().check_unsigned_payload(&payload), Ok(()));
    }

    #[test]
    fn replay_and_wrong_pinned_names_or_digest_are_rejected() {
        let payload = fixture();
        for (nonce, signer, index, digest, error) in [
            (
                [9; DIGEST_BYTES],
                name(2),
                name(3),
                [4; DIGEST_BYTES],
                PayloadError::WrongChallenge,
            ),
            (
                [1; DIGEST_BYTES],
                name(9),
                name(3),
                [4; DIGEST_BYTES],
                PayloadError::WrongSigner,
            ),
            (
                [1; DIGEST_BYTES],
                name(2),
                name(9),
                [4; DIGEST_BYTES],
                PayloadError::WrongIndex,
            ),
            (
                [1; DIGEST_BYTES],
                name(2),
                name(3),
                [9; DIGEST_BYTES],
                PayloadError::DigestMismatch,
            ),
        ] {
            let request = Challenge::from_trusted_parts(nonce, signer, index, digest).unwrap();
            assert_eq!(request.check_unsigned_payload(&payload), Err(error));
        }
    }

    #[test]
    fn malformed_payloads_and_partial_index_are_rejected() {
        let payload = fixture();
        for end in 0..payload.len() {
            assert!(challenge().check_unsigned_payload(&payload[..end]).is_err());
        }
        let mut extra = payload.clone();
        extra.push(0);
        assert!(challenge().check_unsigned_payload(&extra).is_err());
        let mut wrong_type = payload.clone();
        wrong_type[5] ^= 1;
        assert_eq!(
            challenge().check_unsigned_payload(&wrong_type),
            Err(PayloadError::WrongType)
        );
        let mut unsafe_clock = payload.clone();
        let safe_offset = 6 + 2 + NAME_BYTES + 2 + DIGEST_BYTES + CLOCK_PREFIX_BYTES;
        unsafe_clock[safe_offset] = 0;
        assert_eq!(
            challenge().check_unsigned_payload(&unsafe_clock),
            Err(PayloadError::UnsafeClock)
        );
        let mut partial = payload;
        let offset = ATTEST_BYTES - DIGEST_BYTES - 2 - 2;
        partial[offset + 1] = 1;
        assert_eq!(
            challenge().check_unsigned_payload(&partial),
            Err(PayloadError::PartialContents)
        );
    }
}
