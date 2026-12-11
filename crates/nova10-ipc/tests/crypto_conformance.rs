// Dosya Yolu: REPO_ROOT/crates/nova10-ipc/tests/crypto_conformance.rs
// Amac: RustCrypto HMAC ve OS entropy aday testi
// Modul - Rust
// Version: 0.1.0
// Aciklama: RFC 4231, OS entropy ve HELLO challenge conformance
// Bagimli Oldugu Katman: IPC | Test

#[cfg(test)]
mod tests {
    use hmac::{Hmac, Mac};
    use nova10_ipc::{
        auth_transcript::{HelloTranscript, ProofRole},
        challenge::{ChallengeError, ChallengeRegistry},
    };
    use sha2::Sha256;
    use std::time::{Duration, Instant};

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

    fn transcript(session: u8, challenge: u8) -> HelloTranscript {
        HelloTranscript::new([session; 32], [challenge; 32], [3; 32]).unwrap()
    }

    #[test]
    fn real_hello_proof_is_bound_to_role_session_and_challenge() {
        let key = [7; 32]; // Public test vector, not a production credential.
        let input = transcript(1, 2).proof_input(ProofRole::Worker);
        let proof = tag(&key, &input);
        assert!(verify(&key, &input, &proof));
        for changed in [
            transcript(1, 2).proof_input(ProofRole::Host),
            transcript(4, 2).proof_input(ProofRole::Worker),
            transcript(1, 4).proof_input(ProofRole::Worker),
            HelloTranscript::new([1; 32], [2; 32], [4; 32])
                .unwrap()
                .proof_input(ProofRole::Worker),
        ] {
            assert!(!verify(&key, &changed, &proof));
        }
    }

    #[test]
    fn invalid_mac_consumes_real_registry_challenge() {
        let now = Instant::now();
        let mut registry = ChallengeRegistry::new(now);
        let key = [7; 32];
        let valid = tag(&key, &transcript(1, 2).proof_input(ProofRole::Worker));
        registry
            .issue(now, transcript(1, 2), Duration::from_secs(5))
            .unwrap();
        let input = registry.take_worker_input(now, [1; 32]).unwrap();
        let mut wrong = valid;
        wrong[0] ^= 1;
        assert!(!verify(&key, &input, &wrong));
        assert_eq!(
            registry.take_worker_input(now, [1; 32]),
            Err(ChallengeError::UnknownOrConsumed)
        );
        registry
            .issue(now, transcript(4, 5), Duration::from_secs(5))
            .unwrap();
        let fresh = registry.take_worker_input(now, [4; 32]).unwrap();
        assert!(!verify(&key, &fresh, &valid));
        assert!(verify(&key, &fresh, &tag(&key, &fresh)));
    }
    #[test]
    fn os_generated_session_context_rejects_previous_proof() {
        // Session/challenge identifiers are public context. The key and binding
        // below are synthetic fixtures; this is not a real peer handshake.
        let key = [7; 32];
        let binding = [3; 32];
        let mut first_session = [0; 32];
        let mut first_challenge = [0; 32];
        let mut second_session = [0; 32];
        let mut second_challenge = [0; 32];
        for field in [
            &mut first_session,
            &mut first_challenge,
            &mut second_session,
            &mut second_challenge,
        ] {
            getrandom::fill(field).expect("OS entropy failure");
        }
        let now = Instant::now();
        let mut registry = ChallengeRegistry::new(now);
        let first = HelloTranscript::new(first_session, first_challenge, binding).unwrap();
        let second = HelloTranscript::new(second_session, second_challenge, binding).unwrap();
        registry.issue(now, first, Duration::from_secs(5)).unwrap();
        registry.issue(now, second, Duration::from_secs(5)).unwrap();
        let input = registry.take_worker_input(now, first_session).unwrap();
        let proof = tag(&key, &input);
        assert!(verify(&key, &input, &proof));
        let next = registry.take_worker_input(now, second_session).unwrap();
        assert!(!verify(&key, &next, &proof));
        assert!(verify(&key, &next, &tag(&key, &next)));
    }
}
