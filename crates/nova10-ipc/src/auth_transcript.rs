// Dosya Yolu: REPO_ROOT/crates/nova10-ipc/src/auth_transcript.rs
// Amac: Authenticated HELLO icin kanonik transcript kontrati
// Modul - Rust
// Version: 0.1.0
// Aciklama: Domain separation ve sabit boyutlu alanlar; yetki vermez
// Bagimli Oldugu Katman: IPC | Core

use nova10_core::PROTOCOL_VERSION;
use std::fmt;

const DOMAIN: &[u8] = b"NOVA10/WORKER-HELLO/1\0";
pub const AUTH_FIELD_BYTES: usize = 32;
const ROLE_WORKER: u8 = 1;
const ROLE_HOST: u8 = 2;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ProofRole {
    Worker,
    Host,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TranscriptError {
    ZeroField,
    ReusedField,
}

/// Public transcript inputs only. These are not secrets or verified evidence.
/// The eventual host must generate fresh randomness using a reviewed OS CSPRNG.
pub struct HelloTranscript {
    session: [u8; AUTH_FIELD_BYTES],
    challenge: [u8; AUTH_FIELD_BYTES],
    binding: [u8; AUTH_FIELD_BYTES],
}

impl fmt::Debug for HelloTranscript {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("HelloTranscript").finish_non_exhaustive()
    }
}

impl HelloTranscript {
    pub fn new(
        session: [u8; AUTH_FIELD_BYTES],
        challenge: [u8; AUTH_FIELD_BYTES],
        binding: [u8; AUTH_FIELD_BYTES],
    ) -> Result<Self, TranscriptError> {
        let zero = [0; AUTH_FIELD_BYTES];
        if session == zero || challenge == zero || binding == zero {
            return Err(TranscriptError::ZeroField);
        }
        if session == challenge || session == binding || challenge == binding {
            return Err(TranscriptError::ReusedField);
        }
        Ok(Self {
            session,
            challenge,
            binding,
        })
    }

    pub(crate) fn identifiers(&self) -> ([u8; AUTH_FIELD_BYTES], [u8; AUTH_FIELD_BYTES]) {
        (self.session, self.challenge)
    }

    // @dev-id NOVA10-IPC-006
    // @purpose Proof girdisini surum ve yon bilgisi ile kanonik kodlar.
    // @reason Farkli oturum, challenge ve proof yonleri karismamali.
    // @contract Encoding only; no randomness, MAC verification or authorization.
    pub fn proof_input(&self, role: ProofRole) -> Vec<u8> {
        let mut bytes = Vec::with_capacity(DOMAIN.len() + 3 + 3 * AUTH_FIELD_BYTES);
        bytes.extend_from_slice(DOMAIN);
        bytes.extend_from_slice(&PROTOCOL_VERSION.to_be_bytes());
        bytes.push(match role {
            ProofRole::Worker => ROLE_WORKER,
            ProofRole::Host => ROLE_HOST,
        });
        bytes.extend_from_slice(&self.session);
        bytes.extend_from_slice(&self.challenge);
        bytes.extend_from_slice(&self.binding);
        bytes
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn worker_proof_input_has_exact_wire_bytes() {
        let transcript = HelloTranscript::new([1; 32], [2; 32], [3; 32]).unwrap();
        let mut expected = b"NOVA10/WORKER-HELLO/1\0\0\x01\x01".to_vec();
        expected.extend_from_slice(&[1; 32]);
        expected.extend_from_slice(&[2; 32]);
        expected.extend_from_slice(&[3; 32]);
        assert_eq!(transcript.proof_input(ProofRole::Worker), expected);
    }

    #[test]
    fn every_context_field_changes_proof_input() {
        let base = HelloTranscript::new([1; 32], [2; 32], [3; 32]).unwrap();
        let input = base.proof_input(ProofRole::Worker);
        assert_ne!(input, base.proof_input(ProofRole::Host));
        for (session, challenge, binding) in [
            ([4; 32], [2; 32], [3; 32]),
            ([1; 32], [4; 32], [3; 32]),
            ([1; 32], [2; 32], [4; 32]),
        ] {
            let changed = HelloTranscript::new(session, challenge, binding).unwrap();
            assert_ne!(input, changed.proof_input(ProofRole::Worker));
        }
    }

    #[test]
    fn rejects_zero_and_repeated_fields() {
        for (session, challenge, binding) in [
            ([0; 32], [2; 32], [3; 32]),
            ([1; 32], [0; 32], [3; 32]),
            ([1; 32], [2; 32], [0; 32]),
        ] {
            assert!(matches!(
                HelloTranscript::new(session, challenge, binding),
                Err(TranscriptError::ZeroField)
            ));
        }
        for (session, challenge, binding) in [
            ([1; 32], [1; 32], [3; 32]),
            ([1; 32], [2; 32], [1; 32]),
            ([1; 32], [2; 32], [2; 32]),
        ] {
            assert!(matches!(
                HelloTranscript::new(session, challenge, binding),
                Err(TranscriptError::ReusedField)
            ));
        }
    }

    #[test]
    fn debug_does_not_emit_transcript_fields() {
        let transcript = HelloTranscript::new([1; 32], [2; 32], [3; 32]).unwrap();
        assert_eq!(format!("{transcript:?}"), "HelloTranscript { .. }");
    }
}
