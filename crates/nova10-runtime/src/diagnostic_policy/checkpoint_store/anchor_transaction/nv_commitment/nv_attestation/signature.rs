// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/diagnostic_policy/checkpoint_store/anchor_transaction/nv_commitment/nv_attestation/signature.rs
// Amac: TPM ECDSA SHA256 imza formati icin sinirli parser
// Modul - Rust
// Version: 0.1.0
// Aciklama: TPMT_SIGNATURE to fixed width P256 r/s; no signature authority
// Bagimli Oldugu Katman: Runtime | Crypto

//! Parsing is not signature verification. No custom elliptic curve operations.
//! A future reviewed verifier must verify the original TPMS_ATTEST bytes
//! against an independently enrolled P-256 public key.

use super::{sized, take, Challenge, PayloadError, DIGEST_BYTES};

const ECDSA_ALG: [u8; 2] = 0x0018u16.to_be_bytes();
const SHA256_ALG: [u8; 2] = 0x000bu16.to_be_bytes();
const SIGNATURE_BYTES: usize = 2 * DIGEST_BYTES;
const MIN_WIRE_BYTES: usize = 10;
const MAX_WIRE_BYTES: usize = 8 + SIGNATURE_BYTES;

// NIST P-256 group order, big endian. Range check only.
const P256_ORDER: [u8; DIGEST_BYTES] = [
    0xff, 0xff, 0xff, 0xff, 0x00, 0x00, 0x00, 0x00, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff,
    0xff, 0xbc, 0xe6, 0xfa, 0xad, 0xa7, 0x17, 0x9e, 0x84, 0xf3, 0xb9, 0xca, 0xc2, 0xfc, 0x63,
    0x25, 0x51,
];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SignatureError {
    InvalidFormat,
    UnsupportedAlgorithm,
    InvalidScalar,
    Payload(PayloadError),
}

fn scalar(body: &mut &[u8]) -> Result<[u8; DIGEST_BYTES], SignatureError> {
    let size = body.get(..2).ok_or(SignatureError::InvalidFormat)?;
    let length = usize::from(u16::from_be_bytes([size[0], size[1]]));
    if !(1..=DIGEST_BYTES).contains(&length) {
        return Err(SignatureError::InvalidFormat);
    }
    let raw = sized(body, length).map_err(|_| SignatureError::InvalidFormat)?;
    let mut value = [0; DIGEST_BYTES];
    value[DIGEST_BYTES - length..].copy_from_slice(raw);
    if value == [0; DIGEST_BYTES] || value >= P256_ORDER {
        return Err(SignatureError::InvalidScalar);
    }
    Ok(value)
}

/// Unverified fixed-width ECDSA signature. It carries no authority.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct UnverifiedSignature([u8; SIGNATURE_BYTES]);

impl UnverifiedSignature {
    // @dev-id NOVA10-RUNTIME-082
    // @purpose Sinirli TPMT_SIGNATURE ECDSA SHA256 formati ve scalar araligi.
    // @contract No curve computation, public key validation or signature proof.
    pub fn parse(wire: &[u8]) -> Result<Self, SignatureError> {
        if !(MIN_WIRE_BYTES..=MAX_WIRE_BYTES).contains(&wire.len()) {
            return Err(SignatureError::InvalidFormat);
        }
        let mut body = wire;
        if take(&mut body, 2).map_err(|_| SignatureError::InvalidFormat)? != ECDSA_ALG
            || take(&mut body, 2).map_err(|_| SignatureError::InvalidFormat)? != SHA256_ALG
        {
            return Err(SignatureError::UnsupportedAlgorithm);
        }
        let r = scalar(&mut body)?;
        let s = scalar(&mut body)?;
        if !body.is_empty() {
            return Err(SignatureError::InvalidFormat);
        }
        let mut raw = [0; SIGNATURE_BYTES];
        raw[..DIGEST_BYTES].copy_from_slice(&r);
        raw[DIGEST_BYTES..].copy_from_slice(&s);
        Ok(Self(raw))
    }

    pub fn as_raw(&self) -> &[u8; SIGNATURE_BYTES] {
        &self.0
    }
}

/// Original attestation bytes and parsed signature for a future verifier.
/// Structural checks alone never produce a transport Observation.
pub struct UnverifiedAttestation<'a> {
    payload: &'a [u8],
    signature: UnverifiedSignature,
}

impl<'a> UnverifiedAttestation<'a> {
    // @dev-id NOVA10-RUNTIME-083
    // @purpose Tek kullanimli challenge ve exact imza formatini ayni istekte denetler.
    // @contract No signature verification or authenticated observation.
    pub fn parse(
        challenge: Challenge,
        payload: &'a [u8],
        signature: &[u8],
    ) -> Result<Self, SignatureError> {
        challenge
            .check_unsigned_payload(payload)
            .map_err(SignatureError::Payload)?;
        Ok(Self {
            payload,
            signature: UnverifiedSignature::parse(signature)?,
        })
    }

    pub fn payload(&self) -> &[u8] {
        self.payload
    }

    pub fn signature(&self) -> &UnverifiedSignature {
        &self.signature
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn wire(r: &[u8], s: &[u8]) -> Vec<u8> {
        let mut bytes = Vec::new();
        bytes.extend_from_slice(&ECDSA_ALG);
        bytes.extend_from_slice(&SHA256_ALG);
        for scalar in [r, s] {
            bytes.extend_from_slice(&(scalar.len() as u16).to_be_bytes());
            bytes.extend_from_slice(scalar);
        }
        bytes
    }

    #[test]
    fn short_scalars_are_left_padded_and_full_width_is_preserved() {
        let signature = UnverifiedSignature::parse(&wire(&[1], &[2; DIGEST_BYTES])).unwrap();
        let raw = signature.as_raw();
        assert_eq!(&raw[..DIGEST_BYTES - 1], &[0; DIGEST_BYTES - 1]);
        assert_eq!(raw[DIGEST_BYTES - 1], 1);
        assert_eq!(&raw[DIGEST_BYTES..], &[2; DIGEST_BYTES]);
    }

    #[test]
    fn zero_and_out_of_range_scalars_are_rejected() {
        for invalid in [[0; DIGEST_BYTES], P256_ORDER, [0xff; DIGEST_BYTES]] {
            assert_eq!(
                UnverifiedSignature::parse(&wire(&invalid, &[1])),
                Err(SignatureError::InvalidScalar)
            );
            assert_eq!(
                UnverifiedSignature::parse(&wire(&[1], &invalid)),
                Err(SignatureError::InvalidScalar)
            );
        }
        let mut maximum = P256_ORDER;
        maximum[DIGEST_BYTES - 1] -= 1;
        assert!(UnverifiedSignature::parse(&wire(&maximum, &[1])).is_ok());
    }

    #[test]
    fn malformed_lengths_trailing_data_and_wrong_algorithms_are_rejected() {
        let bytes = wire(&[1], &[2]);
        for end in 0..bytes.len() {
            assert!(UnverifiedSignature::parse(&bytes[..end]).is_err());
        }
        let mut extra = bytes.clone();
        extra.push(0);
        assert!(UnverifiedSignature::parse(&extra).is_err());
        let mut wrong_algorithm = bytes;
        wrong_algorithm[1] ^= 1;
        assert_eq!(
            UnverifiedSignature::parse(&wrong_algorithm),
            Err(SignatureError::UnsupportedAlgorithm)
        );
        assert!(UnverifiedSignature::parse(&wire(&[1; DIGEST_BYTES + 1], &[2])).is_err());
        assert!(UnverifiedSignature::parse(&wire(&[], &[2])).is_err());
    }
}
