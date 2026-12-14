// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/chat/session.rs
// Amac: Bellekte sinirli sohbet gecmisi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Exact alternating text messages; no persistence or authority
// Bagimli Oldugu Katman: CLI | Intelligence

use super::ChatError;

const HEADER: &[u8] = b"NOVA10-CHAT/1\n";
const MAX_TURNS: usize = 8;
const MAX_CONTEXT_BYTES: usize = 32_768;
const MAX_REPLY_BYTES: usize = 16_384;

#[derive(Default)]
pub(super) struct Session {
    history: Vec<(String, String)>,
    used: usize,
}

impl Session {
    pub(super) fn reset(&mut self) {
        *self = Self::default();
    }

    // @dev-id NOVA10-CLI-004
    // @purpose Gecmis ve yeni prompt'u sinirli binary frame ile adaptore aktarir.
    // @contract Alternating roles are implicit; no model-provided roles or tools.
    pub(super) fn request(&self, prompt: &str) -> Result<Vec<u8>, ChatError> {
        if self.history.len() >= MAX_TURNS || self.used + prompt.len() > MAX_CONTEXT_BYTES {
            return Err(ChatError::ContextLimit);
        }
        let mut bytes = HEADER.to_vec();
        bytes.push((self.history.len() * 2 + 1) as u8);
        for (user, assistant) in &self.history {
            append(&mut bytes, user);
            append(&mut bytes, assistant);
        }
        append(&mut bytes, prompt);
        Ok(bytes)
    }

    // @dev-id NOVA10-CLI-005
    // @purpose Yalniz basarili ve sinirli cevaplari sohbet gecmisine ekler.
    // @contract Failed turns do not mutate history; explicit reset at limit.
    pub(super) fn remember(&mut self, prompt: String, reply: String) -> Result<(), ChatError> {
        if self.history.len() >= MAX_TURNS
            || reply.len() > MAX_REPLY_BYTES
            || self.used + prompt.len() + reply.len() > MAX_CONTEXT_BYTES
        {
            return Err(ChatError::ContextLimit);
        }
        self.used += prompt.len() + reply.len();
        self.history.push((prompt, reply));
        Ok(())
    }
}

fn append(frame: &mut Vec<u8>, text: &str) {
    frame.extend_from_slice(&(text.len() as u32).to_be_bytes());
    frame.extend_from_slice(text.as_bytes());
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exact_history_is_included_and_reset_removes_it() {
        let mut session = Session::default();
        session.remember("a".into(), "b".into()).unwrap();
        let mut expected = HEADER.to_vec();
        expected.extend_from_slice(b"\x03\0\0\0\x01a\0\0\0\x01b\0\0\0\x01c");
        assert_eq!(session.request("c").unwrap(), expected);
        session.reset();
        let mut expected = HEADER.to_vec();
        expected.extend_from_slice(b"\x01\0\0\0\x01c");
        assert_eq!(session.request("c").unwrap(), expected);
    }

    #[test]
    fn context_limit_is_fail_closed_without_silent_eviction() {
        let mut session = Session::default();
        for _ in 0..MAX_TURNS {
            session.remember("a".into(), "b".into()).unwrap();
        }
        assert_eq!(session.request("c"), Err(ChatError::ContextLimit));
        session.reset();
        let reply = "x".repeat(MAX_REPLY_BYTES);
        session.remember("a".into(), reply.clone()).unwrap();
        assert_eq!(
            session.remember("b".into(), reply),
            Err(ChatError::ContextLimit)
        );
        assert!(session.request("c").is_ok());
    }
}
