// Dosya Yolu: REPO_ROOT/crates/nova10-ipc/tests/fixtures/crypto_probe/src/lib.rs
// Amac: RustCrypto HMAC ve OS entropy aday testi
// Modul - Rust
// Version: 0.1.0
// Aciklama: RFC 4231, proof mismatch ve gercek OS randomness
// Bagimli Oldugu Katman: IPC | Test

#[cfg(test)]
mod tests {
    use hmac::{Hmac, Mac};
    use sha2::Sha256;

    type HmacSha256 = Hmac<Sha256>;

    fn tag(key: &[u8], message: &[u8]) -> [u8; 32] {
        let mut mac = HmacSha256::new_from_slice(key).unwrap();
        mac.update(message);
        mac.finalize().into_bytes().into()
    }

    fn verify(key: &[u8], message: &[u8], proof: &[u8]) -> bool {
        let mut mac = HmacSha256::new_from_slice(key).unwrap();
        mac.update(message);
        mac.verify_slice(proof).is_ok()
    }

    #[test]
    fn rfc_4231_case_one() {
        let key = [0x0b; 20];
        let expected = [
            0xb0, 0x34, 0x4c, 0x61, 0xd8, 0xdb, 0x38, 0x53, 0x5c, 0xa8, 0xaf, 0xce, 0xaf, 0x0b,
            0xf1, 0x2b, 0x88, 0x1d, 0xc2, 0x00, 0xc9, 0x83, 0x3d, 0xa7, 0x26, 0xe9, 0x37, 0x6c,
            0x2e, 0x32, 0xcf, 0xf7,
        ];
        assert_eq!(tag(&key, b"Hi There"), expected);
        assert!(verify(&key, b"Hi There", &expected));
    }

    #[test]
    fn rejects_changed_input_key_and_tag() {
        let key = [0x42; 32];
        let message = b"NOVA10 synthetic proof";
        let valid = tag(&key, message);
        assert!(verify(&key, message, &valid));
        assert!(!verify(&key, b"wrong input", &valid));
        assert!(!verify(&[0x43; 32], message, &valid));
        let mut changed = valid;
        changed[0] ^= 1;
        assert!(!verify(&key, message, &changed));
        assert!(!verify(&key, message, &valid[..31]));
    }

    #[test]
    fn os_entropy_available() {
        let mut first = [0; 32];
        let mut second = [0; 32];
        getrandom::fill(&mut first).expect("OS entropy failure");
        getrandom::fill(&mut second).expect("OS entropy failure");
        assert_ne!(first, [0; 32]);
        assert_ne!(first, second);
    }
}
