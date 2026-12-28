// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/memory_authority/custody.rs
// Amac: Onayli hafiza aktarimini tek kullanimlik native tasiyiciya baglar
// Modul - Rust Authority | Transport Port
// Version: 0.1.0
// Aciklama: Tam payload/target digest, durable CAS portu ve response gate
// Bagimli Oldugu Katman: Runtime | Authority | Trusted Transport

//! Opt-in host-owned custody contract, not a network client or an issuer.
//! Implementations of the consent and transport ports must be independently
//! trusted. Neither a worker nor a model may implement or select them.

use super::{valid_binding, MemoryDisclosureBinding, MemoryDisclosureSession, MemorySessionDenial};
use sha2::{Digest, Sha256};
use std::time::{Duration, SystemTime};

pub const MAX_MEMORY_BYTES: usize = 8192;
pub const MAX_TARGET_BYTES: usize = 16384;
pub const MAX_RESPONSE_BYTES: usize = 65536;
pub const SEND_TIMEOUT: Duration = Duration::from_secs(30);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CustodyDenial {
    InvalidBinding,
    PayloadMismatch,
    TargetMismatch,
    AuthorityDenied,
    ConsentDenied,
    Native(MemorySessionDenial),
    TransportFailed,
    ResponseInvalid,
}

impl From<MemorySessionDenial> for CustodyDenial {
    fn from(value: MemorySessionDenial) -> Self {
        Self::Native(value)
    }
}

/// Durable ledger operations must use atomic exact-binding transitions.
/// A false/ambiguous consume is never permission to send. All methods
/// independently check current authenticated session and consent expiry.
pub trait DurableDisclosureConsent {
    fn preflight(&mut self, binding: &MemoryDisclosureBinding<'_>, digest: &str) -> bool;
    fn consume(&mut self, binding: &MemoryDisclosureBinding<'_>, digest: &str) -> bool;
    fn spent_current(&mut self, binding: &MemoryDisclosureBinding<'_>, digest: &str) -> bool;
    fn finish(&mut self, binding: &MemoryDisclosureBinding<'_>, digest: &str) -> bool;
    fn revoke(&mut self, binding: &MemoryDisclosureBinding<'_>, digest: &str);
}

/// Trusted fixed-destination provider adapter. canonical_target must describe
/// the actual immutable destination/model (Python canonical JSON UTF-8).
/// send must not redirect, retry, modify the fragment or exceed limits.
/// No concrete production implementation is registered by this module.
pub trait NativeMemoryTransport {
    type Error;

    fn canonical_target(&self) -> &str;
    fn send(
        &mut self,
        fragment: &str,
        timeout: Duration,
        max_response_bytes: usize,
    ) -> Result<Vec<u8>, Self::Error>;
}

fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

// @dev-id NOVA10-PROJECTMEM-NATIVE-005
// @contract Match Python candidate_digest exactly, after strict ASCII ID,
// digest and revision validation. No untrusted JSON interpolation.
pub fn consent_binding_digest(
    binding: &MemoryDisclosureBinding<'_>,
) -> Result<String, CustodyDenial> {
    if !valid_binding(binding) {
        return Err(CustodyDenial::InvalidBinding);
    }
    let records: Vec<_> = binding
        .records
        .iter()
        .map(|row| {
            format!(
                "[\"{}\",{},\"{}\"]",
                row.record_id, row.revision, row.content_sha256
            )
        })
        .collect();
    let canonical = format!(
        "[\"nova10-memory-consent-v1\",\"{}\",\"{}\",\"{}\",\"{}\",\"{}\",{},\"{}\",\"{}\",[{}]]",
        binding.principal_id,
        binding.project_id,
        binding.session_id,
        binding.request_id,
        binding.goal_id,
        binding.membership_revision,
        binding.target_sha256,
        binding.payload_sha256,
        records.join(",")
    );
    Ok(digest(canonical.as_bytes()))
}

fn check_target(
    transport: &impl NativeMemoryTransport,
    binding: &MemoryDisclosureBinding<'_>,
) -> Result<(), CustodyDenial> {
    let target = transport.canonical_target();
    if target.is_empty()
        || target.len() > MAX_TARGET_BYTES
        || !target.is_ascii()
        || digest(target.as_bytes()) != binding.target_sha256
    {
        return Err(CustodyDenial::TargetMismatch);
    }
    Ok(())
}

fn current(
    session: &mut MemoryDisclosureSession,
    binding: &MemoryDisclosureBinding<'_>,
    authorize_current: &mut impl FnMut(&MemoryDisclosureBinding<'_>) -> Option<u64>,
) -> Result<(), CustodyDenial> {
    // Trusted callback re-reads principal, project, membership, goal,
    // records and destination; its returned policy revision is not a grant.
    match authorize_current(binding) {
        Some(revision) => {
            session.observe_policy_revision(revision);
            Ok(())
        }
        None => {
            session.close();
            Err(CustodyDenial::AuthorityDenied)
        }
    }
}

// @dev-id NOVA10-PROJECTMEM-NATIVE-006
// @contract A single serialized attempt owns the exact immutable bytes and
// native session transition. No response is released before both gates finish.
// The trusted caller must already have admitted a current independent grant.
pub fn disclose_once(
    session: &mut MemoryDisclosureSession,
    binding: &MemoryDisclosureBinding<'_>,
    fragment: &str,
    consent: &mut impl DurableDisclosureConsent,
    transport: &mut impl NativeMemoryTransport,
    mut authorize_current: impl FnMut(&MemoryDisclosureBinding<'_>) -> Option<u64>,
    mut now: impl FnMut() -> SystemTime,
) -> Result<Vec<u8>, CustodyDenial> {
    let receipt_digest = consent_binding_digest(binding)?;
    if fragment.is_empty()
        || fragment.len() > MAX_MEMORY_BYTES
        || digest(fragment.as_bytes()) != binding.payload_sha256
    {
        return Err(CustodyDenial::PayloadMismatch);
    }
    check_target(transport, binding)?;
    current(session, binding, &mut authorize_current)?;
    session.preflight(binding, now())?;
    if !consent.preflight(binding, &receipt_digest) {
        return Err(CustodyDenial::ConsentDenied);
    }
    // Never revoke someone else's winning durable CAS on an unsuccessful
    // consume; burn only this native request on a failed/ambiguous consume.
    if !consent.consume(binding, &receipt_digest) {
        session.revoke(binding.request_id);
        return Err(CustodyDenial::ConsentDenied);
    }
    let outcome = (|| {
        current(session, binding, &mut authorize_current)?;
        check_target(transport, binding)?;
        if !consent.spent_current(binding, &receipt_digest) {
            return Err(CustodyDenial::ConsentDenied);
        }
        let started = now();
        session.begin(binding, started)?;
        let response = transport
            .send(fragment, SEND_TIMEOUT, MAX_RESPONSE_BYTES)
            .map_err(|_| CustodyDenial::TransportFailed)?;
        let ended = now();
        session.tick(ended)?;
        if response.is_empty()
            || response.len() > MAX_RESPONSE_BYTES
            || std::str::from_utf8(&response).is_err()
            || !ended
                .duration_since(started)
                .is_ok_and(|elapsed| elapsed <= SEND_TIMEOUT)
        {
            return Err(CustodyDenial::ResponseInvalid);
        }
        current(session, binding, &mut authorize_current)?;
        check_target(transport, binding)?;
        session.finish(binding, now())?;
        if !consent.finish(binding, &receipt_digest) {
            return Err(CustodyDenial::ConsentDenied);
        }
        // The terminal receipt cannot be reopened; final policy/clock
        // revalidation may still discard a late result without retry.
        current(session, binding, &mut authorize_current)?;
        session.check(binding, now(), super::DisclosurePhase::Terminal)?;
        Ok(response)
    })();
    if outcome.is_err() {
        session.revoke(binding.request_id);
        consent.revoke(binding, &receipt_digest);
    }
    outcome
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        authority::EnvelopeStatus,
        memory_authority::{MemoryDisclosureSnapshot, MemoryRecordBinding},
    };
    use std::time::UNIX_EPOCH;

    const TARGET: &str =
        r#"["nemotron","http://127.0.0.1:8080/v1/chat/completions","fixture-model"]"#;
    const PAYLOAD: &str = r#"{"kind":"untrusted_retrieved_text","records":[{"ref":1,"kind":"decision","evidence":"user_approved","text":"Fixture","source":"fixture"}]}"#;
    const TARGET_HASH: &str = "9fb9cc8d6759dff725a2033c03c15e6c3f70c4600ffbcfba32cbbc3b04516937";
    const PAYLOAD_HASH: &str = "ea788d40cb8b9829f2eca49888a20bf543d42606f591fe847d1bcbadcf35dff0";
    const RECEIPT: &str = "bb6b85942a2a1bbad453aa0c4ec0442732bf4326601213d36a47f3ae034764f8";
    const RECORDS: [MemoryRecordBinding<'static>; 1] = [MemoryRecordBinding {
        record_id: "record-a",
        revision: 1,
        content_sha256: "2ab25f10948b26d75da5b1623465c24e8ad39e11a3295c95c810e99dfa56e462",
    }];

    fn binding() -> MemoryDisclosureBinding<'static> {
        MemoryDisclosureBinding {
            principal_id: "principal-a",
            project_id: "project-a",
            session_id: "session-a",
            request_id: "request-a",
            goal_id: "goal-a",
            target_sha256: TARGET_HASH,
            payload_sha256: PAYLOAD_HASH,
            membership_revision: 1,
            records: &RECORDS,
        }
    }

    fn session() -> MemoryDisclosureSession {
        let mut session =
            MemoryDisclosureSession::new("principal-a", "project-a", "session-a", 2, UNIX_EPOCH)
                .unwrap();
        session
            .admit(
                MemoryDisclosureSnapshot {
                    grant_id: "grant-a",
                    status: EnvelopeStatus::Active,
                    issued_at: UNIX_EPOCH,
                    expires_at: UNIX_EPOCH + Duration::from_secs(60),
                    policy_revision: 2,
                    binding: binding(),
                },
                UNIX_EPOCH,
            )
            .unwrap();
        session
    }

    #[derive(Default)]
    struct Ledger {
        spent: bool,
        deny_consume: bool,
        deny_spent: bool,
        deny_finish: bool,
        revoked: bool,
        finished: bool,
    }

    impl DurableDisclosureConsent for Ledger {
        fn preflight(&mut self, _: &MemoryDisclosureBinding<'_>, hash: &str) -> bool {
            hash == RECEIPT && !self.spent && !self.revoked && !self.finished
        }

        fn consume(&mut self, binding: &MemoryDisclosureBinding<'_>, hash: &str) -> bool {
            if self.deny_consume || !self.preflight(binding, hash) {
                return false;
            }
            self.spent = true;
            true
        }

        fn spent_current(&mut self, _: &MemoryDisclosureBinding<'_>, hash: &str) -> bool {
            hash == RECEIPT && self.spent && !self.deny_spent && !self.revoked && !self.finished
        }

        fn finish(&mut self, binding: &MemoryDisclosureBinding<'_>, hash: &str) -> bool {
            if self.deny_finish || !self.spent_current(binding, hash) {
                return false;
            }
            self.finished = true;
            true
        }

        fn revoke(&mut self, _: &MemoryDisclosureBinding<'_>, hash: &str) {
            assert_eq!(hash, RECEIPT);
            self.revoked = true;
        }
    }

    struct Transport {
        target: &'static str,
        calls: usize,
        response: Option<Vec<u8>>,
    }

    impl Default for Transport {
        fn default() -> Self {
            Self {
                target: TARGET,
                calls: 0,
                response: Some(b"fixture response".to_vec()),
            }
        }
    }

    impl NativeMemoryTransport for Transport {
        type Error = ();

        fn canonical_target(&self) -> &str {
            self.target
        }

        fn send(
            &mut self,
            fragment: &str,
            timeout: Duration,
            limit: usize,
        ) -> Result<Vec<u8>, Self::Error> {
            self.calls += 1;
            assert_eq!(fragment, PAYLOAD);
            assert_eq!(timeout, SEND_TIMEOUT);
            assert_eq!(limit, MAX_RESPONSE_BYTES);
            self.response.take().ok_or(())
        }
    }

    fn allowed(_: &MemoryDisclosureBinding<'_>) -> Option<u64> {
        Some(2)
    }

    fn attempt(
        session: &mut MemoryDisclosureSession,
        ledger: &mut Ledger,
        transport: &mut Transport,
    ) -> Result<Vec<u8>, CustodyDenial> {
        disclose_once(
            session,
            &binding(),
            PAYLOAD,
            ledger,
            transport,
            allowed,
            || UNIX_EPOCH,
        )
    }

    #[test]
    fn python_receipt_digest_and_exact_fragment_match() {
        assert_eq!(digest(TARGET.as_bytes()), TARGET_HASH);
        assert_eq!(digest(PAYLOAD.as_bytes()), PAYLOAD_HASH);
        assert_eq!(consent_binding_digest(&binding()).unwrap(), RECEIPT);
        let mut wrong = binding();
        wrong.request_id = "bad\"id";
        assert_eq!(
            consent_binding_digest(&wrong),
            Err(CustodyDenial::InvalidBinding)
        );
    }

    #[test]
    fn successful_send_is_single_use_across_native_session_recreation() {
        let mut native = session();
        let mut ledger = Ledger::default();
        let mut transport = Transport::default();
        assert_eq!(
            attempt(&mut native, &mut ledger, &mut transport).unwrap(),
            b"fixture response".to_vec()
        );
        assert!(ledger.finished);
        assert!(attempt(&mut native, &mut ledger, &mut transport).is_err());
        assert_eq!(
            attempt(&mut session(), &mut ledger, &mut transport),
            Err(CustodyDenial::ConsentDenied)
        );
        assert_eq!(transport.calls, 1);
    }

    #[test]
    fn changed_payload_or_target_never_consumes_consent() {
        let mut native = session();
        let mut ledger = Ledger::default();
        let mut transport = Transport::default();
        assert_eq!(
            disclose_once(
                &mut native,
                &binding(),
                "different",
                &mut ledger,
                &mut transport,
                allowed,
                || UNIX_EPOCH
            ),
            Err(CustodyDenial::PayloadMismatch)
        );
        transport.target = "wrong target";
        assert_eq!(
            attempt(&mut native, &mut ledger, &mut transport),
            Err(CustodyDenial::TargetMismatch)
        );
        assert!(!ledger.spent);
        assert_eq!(transport.calls, 0);
    }

    #[test]
    fn no_native_grant_or_current_policy_never_sends() {
        let mut native =
            MemoryDisclosureSession::new("principal-a", "project-a", "session-a", 2, UNIX_EPOCH)
                .unwrap();
        let mut ledger = Ledger::default();
        let mut transport = Transport::default();
        assert!(attempt(&mut native, &mut ledger, &mut transport).is_err());
        assert!(!ledger.spent);
        let mut native = session();
        let mut checks = 0;
        assert!(disclose_once(
            &mut native,
            &binding(),
            PAYLOAD,
            &mut ledger,
            &mut transport,
            |_| {
                checks += 1;
                Some(if checks == 1 { 2 } else { 3 })
            },
            || UNIX_EPOCH
        )
        .is_err());
        assert!(ledger.revoked);
        assert_eq!(transport.calls, 0);
    }

    #[test]
    fn failed_consume_does_not_revoke_winning_receipt() {
        let mut native = session();
        let mut ledger = Ledger {
            deny_consume: true,
            ..Ledger::default()
        };
        let mut transport = Transport::default();
        assert_eq!(
            attempt(&mut native, &mut ledger, &mut transport),
            Err(CustodyDenial::ConsentDenied)
        );
        assert!(!ledger.revoked);
        ledger.deny_consume = false;
        assert!(attempt(&mut native, &mut ledger, &mut transport).is_err());
        assert_eq!(transport.calls, 0);
    }

    #[test]
    fn revoked_spent_receipt_blocks_transport() {
        let mut ledger = Ledger {
            deny_spent: true,
            ..Ledger::default()
        };
        let mut transport = Transport::default();
        assert_eq!(
            attempt(&mut session(), &mut ledger, &mut transport),
            Err(CustodyDenial::ConsentDenied)
        );
        assert!(ledger.revoked);
        assert_eq!(transport.calls, 0);
    }

    #[test]
    fn transport_failure_and_invalid_response_burn_grant() {
        for response in [
            None,
            Some(vec![0xff]),
            Some(vec![0; MAX_RESPONSE_BYTES + 1]),
        ] {
            let mut native = session();
            let mut ledger = Ledger::default();
            let mut transport = Transport {
                response,
                ..Transport::default()
            };
            assert!(attempt(&mut native, &mut ledger, &mut transport).is_err());
            assert!(ledger.revoked);
            assert!(attempt(&mut native, &mut ledger, &mut transport).is_err());
            assert_eq!(transport.calls, 1);
        }
    }

    #[test]
    fn late_revocation_or_consent_finish_denial_suppresses_response() {
        let mut native = session();
        let mut ledger = Ledger::default();
        let mut transport = Transport::default();
        let mut checks = 0;
        assert_eq!(
            disclose_once(
                &mut native,
                &binding(),
                PAYLOAD,
                &mut ledger,
                &mut transport,
                |_| {
                    checks += 1;
                    (checks < 3).then_some(2)
                },
                || UNIX_EPOCH
            ),
            Err(CustodyDenial::AuthorityDenied)
        );
        assert!(ledger.revoked);
        assert_eq!(transport.calls, 1);

        let mut ledger = Ledger {
            deny_finish: true,
            ..Ledger::default()
        };
        let mut transport = Transport::default();
        assert_eq!(
            attempt(&mut session(), &mut ledger, &mut transport),
            Err(CustodyDenial::ConsentDenied)
        );
        assert!(ledger.revoked);
        assert_eq!(transport.calls, 1);
    }

    #[test]
    fn late_timeout_or_clock_rollback_suppresses_response() {
        for late in [UNIX_EPOCH + Duration::from_secs(32), UNIX_EPOCH] {
            let start = UNIX_EPOCH + Duration::from_secs(1);
            let mut native = session();
            let mut ledger = Ledger::default();
            let mut transport = Transport::default();
            let mut times = [start, start, late, late].into_iter();
            assert!(disclose_once(
                &mut native,
                &binding(),
                PAYLOAD,
                &mut ledger,
                &mut transport,
                allowed,
                || times.next().unwrap()
            )
            .is_err());
            assert!(ledger.revoked);
            assert_eq!(transport.calls, 1);
        }
    }
}
