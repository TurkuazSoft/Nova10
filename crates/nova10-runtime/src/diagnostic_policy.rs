// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/diagnostic_policy.rs
// Amac: Host onayli yan etkisiz tanilama politikasi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Default deny, tek kullanimli onay ve sinirli bellek ici islem
// Bagimli Oldugu Katman: Runtime | Core | IPC

//! Host-local diagnostic policy prototype. Not worker admission, sandbox,
//! a general dispatcher, a capability token, or durable task execution.
//! Never call approval creation based on a worker claim or model output.

use nova10_core::RequestId;
use nova10_ipc::envelope::{decode_envelope, EnvelopeError, MessageKind};
use std::{
    collections::HashMap,
    time::{Duration, Instant},
};

#[cfg(feature = "experimental-auth")]
pub mod checkpoint_store;

const COUNT_UTF8_BYTES: &str = "COUNT_UTF8_BYTES";
pub const MAX_DIAGNOSTIC_INPUT_BYTES: usize = 4096;
pub const DIAGNOSTIC_APPROVAL_LIFETIME: Duration = Duration::from_secs(30);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DiagnosticError {
    Denied,
    InvalidEnvelope(EnvelopeError),
    InvalidKind,
    ForbiddenOperation,
    InputTooLarge,
    ApprovalMismatch,
    ApprovalExpired,
    ClockRegression,
}

/// A parsed, untrusted proposal. Its private fields carry no authority.
/// Deliberately no Debug, Clone, or serialization implementation.
#[must_use]
pub struct DiagnosticProposal {
    request_id: RequestId,
    input: String,
}

impl DiagnosticProposal {
    // @dev-id NOVA10-RUNTIME-021
    // @purpose Sadece sinirli ve tanimli saf islem onerisi parse edilir.
    // @reason Worker payload'i komut veya capability olarak yorumlanmamali.
    // @contract Parsing is not approval.
    pub fn parse(frame: &[u8]) -> Result<Self, DiagnosticError> {
        let envelope = decode_envelope(frame).map_err(DiagnosticError::InvalidEnvelope)?;
        if envelope.kind != MessageKind::Request {
            return Err(DiagnosticError::InvalidKind);
        }
        let (operation, input) = envelope
            .payload
            .split_once('\n')
            .ok_or(DiagnosticError::ForbiddenOperation)?;
        if operation != COUNT_UTF8_BYTES {
            return Err(DiagnosticError::ForbiddenOperation);
        }
        if input.len() > MAX_DIAGNOSTIC_INPUT_BYTES {
            return Err(DiagnosticError::InputTooLarge);
        }
        Ok(Self {
            request_id: envelope.request_id,
            input: input.to_owned(),
        })
    }

    pub fn request_id(&self) -> &RequestId {
        &self.request_id
    }

    /// Trusted host may inspect the exact proposed input before approval.
    /// Do not log this value or treat it as an executable instruction.
    pub fn input(&self) -> &str {
        &self.input
    }
}

struct Approval {
    proposal: DiagnosticProposal,
    issued_at: Instant,
}

/// Host-local result of the only supported pure diagnostic operation.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct DiagnosticResult {
    pub utf8_bytes: usize,
}

/// Host-local task state, not a durable receipt or execution capability.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DiagnosticStatus {
    Unapproved,
    Proposed,
    Approved,
    Completed(DiagnosticResult),
    Rejected(DiagnosticError),
    Revoked,
    Recovered,
}

#[derive(Default)]
enum DiagnosticState {
    #[default]
    Unapproved,
    Proposed(DiagnosticProposal),
    Approved(Approval),
    Completed(DiagnosticResult),
    Rejected(DiagnosticError),
    Revoked,
    Recovered,
}

/// Default deny; no peer-controlled permit, grant list, or dispatch method.
/// Exactly one approved proposal can be evaluated; any attempt consumes it.
/// Terminal states preserve the first outcome and retain no proposal input.
#[derive(Default)]
pub struct DiagnosticGate {
    state: DiagnosticState,
}

impl DiagnosticGate {
    // @dev-id NOVA10-RUNTIME-043
    // @purpose Host incelemesi icin yetkisiz oneriyi beklemeye alir.
    // @reason Oneri parse edilmesi acik host onayi yerine gecmemeli.
    // @contract Local memory only; no worker admission or durable intent.
    pub fn propose(proposal: DiagnosticProposal) -> Self {
        Self {
            state: DiagnosticState::Proposed(proposal),
        }
    }

    pub fn pending_proposal(&self) -> Option<&DiagnosticProposal> {
        match &self.state {
            DiagnosticState::Proposed(proposal) => Some(proposal),
            _ => None,
        }
    }

    pub fn status(&self) -> DiagnosticStatus {
        match &self.state {
            DiagnosticState::Unapproved => DiagnosticStatus::Unapproved,
            DiagnosticState::Proposed(_) => DiagnosticStatus::Proposed,
            DiagnosticState::Approved(_) => DiagnosticStatus::Approved,
            DiagnosticState::Completed(result) => DiagnosticStatus::Completed(*result),
            DiagnosticState::Rejected(error) => DiagnosticStatus::Rejected(*error),
            DiagnosticState::Revoked => DiagnosticStatus::Revoked,
            DiagnosticState::Recovered => DiagnosticStatus::Recovered,
        }
    }

    // @dev-id NOVA10-RUNTIME-044
    // @purpose Yalniz bekleyen tam oneriyi trusted host onayina gecirir.
    // @reason Terminal durumlar yeniden onaylanmamali ve deadline yenilenmemeli.
    // @contract Host supplies explicit approval and monotonic time.
    pub fn approve_pending(&mut self, now: Instant) -> Result<(), DiagnosticError> {
        let state = std::mem::take(&mut self.state);
        match state {
            DiagnosticState::Proposed(proposal) => {
                self.state = DiagnosticState::Approved(Approval {
                    proposal,
                    issued_at: now,
                });
                Ok(())
            }
            other => {
                self.state = other;
                Err(DiagnosticError::Denied)
            }
        }
    }

    // @dev-id NOVA10-RUNTIME-022
    // @purpose Trusted host tarafindan incelenmis tam oneriyi onaya baglar.
    // @reason Istek ID'si veya operation adi tek basina yeterli degil.
    // @contract Explicit trusted-host decision only; no process admission.
    pub fn approve(proposal: DiagnosticProposal, now: Instant) -> Self {
        Self {
            state: DiagnosticState::Approved(Approval {
                proposal,
                issued_at: now,
            }),
        }
    }

    // @dev-id NOVA10-RUNTIME-023
    // @purpose Tek kullanimli onayi tuketir ve saf tanilama sonucunu hesaplar.
    // @reason Replay, payload degisimi ve suresi gecmis onay engellenmeli.
    // @contract No OS side effect; host clock only; no live worker dispatch.
    pub fn evaluate(
        &mut self,
        now: Instant,
        frame: &[u8],
    ) -> Result<DiagnosticResult, DiagnosticError> {
        let state = std::mem::take(&mut self.state);
        let approval = match state {
            DiagnosticState::Approved(approval) => approval,
            DiagnosticState::Proposed(_) => {
                self.state = DiagnosticState::Rejected(DiagnosticError::Denied);
                return Err(DiagnosticError::Denied);
            }
            other => {
                self.state = other;
                return Err(DiagnosticError::Denied);
            }
        };
        let result = Self::evaluate_approved(approval, now, frame);
        self.state = match result {
            Ok(value) => DiagnosticState::Completed(value),
            Err(error) => DiagnosticState::Rejected(error),
        };
        result
    }

    fn evaluate_approved(
        approval: Approval,
        now: Instant,
        frame: &[u8],
    ) -> Result<DiagnosticResult, DiagnosticError> {
        let age = now
            .checked_duration_since(approval.issued_at)
            .ok_or(DiagnosticError::ClockRegression)?;
        if age >= DIAGNOSTIC_APPROVAL_LIFETIME {
            return Err(DiagnosticError::ApprovalExpired);
        }
        let proposal = DiagnosticProposal::parse(frame)?;
        if proposal.request_id != approval.proposal.request_id
            || proposal.input != approval.proposal.input
        {
            return Err(DiagnosticError::ApprovalMismatch);
        }
        Ok(DiagnosticResult {
            utf8_bytes: proposal.input.len(),
        })
    }

    pub fn revoke(&mut self) {
        if matches!(
            self.status(),
            DiagnosticStatus::Unapproved | DiagnosticStatus::Proposed | DiagnosticStatus::Approved
        ) {
            self.state = DiagnosticState::Revoked;
        }
    }
}

/// Experimental bounded, host-local task history. Never evict a used ID.
pub const MAX_DIAGNOSTIC_TASKS: usize = 128;
const CHECKPOINT_HEADER: &str = "NOVA10-DIAGNOSTIC-IDS/1";
const MAX_CHECKPOINT_BYTES: usize = 16 * 1024;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CheckpointError {
    Oversized,
    InvalidFormat,
    InvalidRequestId,
    CapacityExhausted,
    NonCanonicalOrder,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DiagnosticLedgerError {
    DuplicateRequest,
    CapacityExhausted,
    UnknownRequest,
    Policy(DiagnosticError),
}

/// Owns each gate for its entire ledger lifetime. Checkpoint data alone is
/// not durable or authenticated. Only the pure diagnostic
/// operation is available; no worker dispatch or admission path exists.
#[derive(Default)]
pub struct DiagnosticLedger {
    tasks: HashMap<RequestId, DiagnosticGate>,
}

impl DiagnosticLedger {
    // @dev-id NOVA10-RUNTIME-045
    // @purpose Tekil request ID'yi sinirli ledger omru boyunca saklar.
    // @reason Terminal kaydi silmek ayni ID'nin tekrar onaylanmasina yol acar.
    // @contract Host-local memory; no eviction, reset, persistence or dispatch.
    pub fn submit(
        &mut self,
        proposal: DiagnosticProposal,
    ) -> Result<RequestId, DiagnosticLedgerError> {
        let id = proposal.request_id().clone();
        if self.tasks.contains_key(&id) {
            return Err(DiagnosticLedgerError::DuplicateRequest);
        }
        if self.tasks.len() >= MAX_DIAGNOSTIC_TASKS {
            return Err(DiagnosticLedgerError::CapacityExhausted);
        }
        self.tasks
            .insert(id.clone(), DiagnosticGate::propose(proposal));
        Ok(id)
    }

    // @dev-id NOVA10-RUNTIME-047
    // @purpose Kullanilmis ID'leri deterministik ve sinirli checkpoint'e aktarir.
    // @reason Onay, payload veya monotonic timestamp diske tasinmamali.
    // @contract Trusted host snapshot only; no storage, integrity or durability.
    pub fn checkpoint_ids(&self) -> String {
        use std::fmt::Write;
        let mut ids: Vec<_> = self.tasks.keys().map(RequestId::as_str).collect();
        ids.sort_unstable();
        let mut checkpoint = String::new();
        writeln!(&mut checkpoint, "{CHECKPOINT_HEADER}").unwrap();
        writeln!(&mut checkpoint, "{}", ids.len()).unwrap();
        for id in ids {
            writeln!(&mut checkpoint, "{id}").unwrap();
        }
        checkpoint
    }

    // @dev-id NOVA10-RUNTIME-048
    // @purpose Checkpoint ID'lerini yetkisiz terminal kayit olarak geri yukler.
    // @reason Restart sonrasi eski onaylar veya sonuc iddialari canlanmamali.
    // @contract Trusted complete checkpoint only; no authenticity or rollback proof.
    pub fn recover_ids(bytes: &[u8]) -> Result<Self, CheckpointError> {
        if bytes.len() > MAX_CHECKPOINT_BYTES {
            return Err(CheckpointError::Oversized);
        }
        let source = std::str::from_utf8(bytes).map_err(|_| CheckpointError::InvalidFormat)?;
        if !source.ends_with('\n') {
            return Err(CheckpointError::InvalidFormat);
        }
        let mut lines = source.split_terminator('\n');
        if lines.next() != Some(CHECKPOINT_HEADER) {
            return Err(CheckpointError::InvalidFormat);
        }
        let raw_count = lines.next().ok_or(CheckpointError::InvalidFormat)?;
        let count: usize = raw_count
            .parse()
            .map_err(|_| CheckpointError::InvalidFormat)?;
        if raw_count != count.to_string() {
            return Err(CheckpointError::InvalidFormat);
        }
        if count > MAX_DIAGNOSTIC_TASKS {
            return Err(CheckpointError::CapacityExhausted);
        }
        let mut recovered = Self::default();
        let mut previous = None;
        for _ in 0..count {
            let raw_id = lines.next().ok_or(CheckpointError::InvalidFormat)?;
            let id = RequestId::parse(raw_id).map_err(|_| CheckpointError::InvalidRequestId)?;
            if previous.is_some_and(|last| last >= raw_id) {
                return Err(CheckpointError::NonCanonicalOrder);
            }
            previous = Some(raw_id);
            recovered.tasks.insert(
                id,
                DiagnosticGate {
                    state: DiagnosticState::Recovered,
                },
            );
        }
        if lines.next().is_some() {
            return Err(CheckpointError::InvalidFormat);
        }
        Ok(recovered)
    }

    pub fn len(&self) -> usize {
        self.tasks.len()
    }

    pub fn is_empty(&self) -> bool {
        self.tasks.is_empty()
    }

    pub fn status(&self, id: &RequestId) -> Option<DiagnosticStatus> {
        self.tasks.get(id).map(DiagnosticGate::status)
    }

    pub fn pending_proposal(&self, id: &RequestId) -> Option<&DiagnosticProposal> {
        self.tasks
            .get(id)
            .and_then(DiagnosticGate::pending_proposal)
    }

    fn task_mut(&mut self, id: &RequestId) -> Result<&mut DiagnosticGate, DiagnosticLedgerError> {
        self.tasks
            .get_mut(id)
            .ok_or(DiagnosticLedgerError::UnknownRequest)
    }

    // @dev-id NOVA10-RUNTIME-046
    // @purpose Trusted host kararini ledger icindeki degismez oneriye baglar.
    // @reason Ayni request ID icin yeni payload veya gate kabul edilmemeli.
    // @contract Explicit host decision only; ID is not a capability.
    pub fn approve(&mut self, id: &RequestId, now: Instant) -> Result<(), DiagnosticLedgerError> {
        self.task_mut(id)?
            .approve_pending(now)
            .map_err(DiagnosticLedgerError::Policy)
    }

    pub fn evaluate(
        &mut self,
        id: &RequestId,
        now: Instant,
        frame: &[u8],
    ) -> Result<DiagnosticResult, DiagnosticLedgerError> {
        self.task_mut(id)?
            .evaluate(now, frame)
            .map_err(DiagnosticLedgerError::Policy)
    }

    pub fn revoke(&mut self, id: &RequestId) -> Result<(), DiagnosticLedgerError> {
        self.task_mut(id)?.revoke();
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use nova10_ipc::encode_frame;

    fn request(id: &str, operation: &str, input: &str) -> Vec<u8> {
        encode_frame(&format!("1\nREQUEST\n{id}\n{operation}\n{input}")).unwrap()
    }

    fn approved(frame: &[u8], now: Instant) -> DiagnosticGate {
        DiagnosticGate::approve(DiagnosticProposal::parse(frame).unwrap(), now)
    }

    #[test]
    fn default_deny_even_for_valid_diagnostic() {
        let frame = request("task-1", COUNT_UTF8_BYTES, "abc");
        assert_eq!(
            DiagnosticGate::default().evaluate(Instant::now(), &frame),
            Err(DiagnosticError::Denied)
        );
    }

    #[test]
    fn exact_approved_unicode_input_evaluated_once() {
        let now = Instant::now();
        let frame = request("task-1", COUNT_UTF8_BYTES, "Türkçe");
        let mut gate = approved(&frame, now);
        assert_eq!(
            gate.evaluate(now, &frame),
            Ok(DiagnosticResult { utf8_bytes: 8 })
        );
        assert_eq!(gate.evaluate(now, &frame), Err(DiagnosticError::Denied));
    }

    #[test]
    fn changed_request_or_payload_consumes_approval() {
        let now = Instant::now();
        let original = request("task-1", COUNT_UTF8_BYTES, "abc");
        for modified in [
            request("task-2", COUNT_UTF8_BYTES, "abc"),
            request("task-1", COUNT_UTF8_BYTES, "xyz"),
        ] {
            let mut gate = approved(&original, now);
            assert_eq!(
                gate.evaluate(now, &modified),
                Err(DiagnosticError::ApprovalMismatch)
            );
            assert_eq!(gate.evaluate(now, &original), Err(DiagnosticError::Denied));
        }
    }

    #[test]
    fn privileged_operations_and_message_kinds_are_not_supported() {
        for operation in [
            "PROCESS_LAUNCH",
            "FILESYSTEM_READ",
            "FILESYSTEM_WRITE",
            "NETWORK",
            "SECRET_READ",
            "MODEL_INFERENCE",
            "PLUGIN_INVOKE",
            "count_utf8_bytes",
        ] {
            assert!(matches!(
                DiagnosticProposal::parse(&request("task-1", operation, "")),
                Err(DiagnosticError::ForbiddenOperation)
            ));
        }
        for kind in ["HELLO", "HEARTBEAT", "RESULT", "ERROR"] {
            let frame = encode_frame(&format!("1\n{kind}\ntask-1\n")).unwrap();
            assert!(matches!(
                DiagnosticProposal::parse(&frame),
                Err(DiagnosticError::InvalidKind)
            ));
        }
    }

    #[test]
    fn malformed_request_consumes_approval() {
        let now = Instant::now();
        let frame = request("task-1", COUNT_UTF8_BYTES, "abc");
        let mut gate = approved(&frame, now);
        assert!(matches!(
            gate.evaluate(now, &[0]),
            Err(DiagnosticError::InvalidEnvelope(_))
        ));
        assert_eq!(gate.evaluate(now, &frame), Err(DiagnosticError::Denied));
    }

    #[test]
    fn input_bound_is_measured_in_bytes() {
        let frame = request("task-1", COUNT_UTF8_BYTES, &"é".repeat(2048));
        assert!(DiagnosticProposal::parse(&frame).is_ok());
        let frame = request("task-1", COUNT_UTF8_BYTES, &"é".repeat(2049));
        assert!(matches!(
            DiagnosticProposal::parse(&frame),
            Err(DiagnosticError::InputTooLarge)
        ));
    }

    #[test]
    fn exact_deadline_and_regression_revoke_approval() {
        let now = Instant::now();
        let frame = request("task-1", COUNT_UTF8_BYTES, "abc");
        let mut gate = approved(&frame, now);
        assert_eq!(
            gate.evaluate(now + DIAGNOSTIC_APPROVAL_LIFETIME, &frame),
            Err(DiagnosticError::ApprovalExpired)
        );
        assert_eq!(gate.evaluate(now, &frame), Err(DiagnosticError::Denied));
        let mut gate = approved(&frame, now + Duration::from_secs(1));
        assert_eq!(
            gate.evaluate(now, &frame),
            Err(DiagnosticError::ClockRegression)
        );
        assert_eq!(gate.evaluate(now, &frame), Err(DiagnosticError::Denied));
    }

    #[test]
    fn proposal_requires_explicit_host_approval() {
        let now = Instant::now();
        let frame = request("task-1", COUNT_UTF8_BYTES, "abc");
        let mut gate = DiagnosticGate::propose(DiagnosticProposal::parse(&frame).unwrap());
        assert_eq!(gate.status(), DiagnosticStatus::Proposed);
        assert_eq!(gate.pending_proposal().unwrap().input(), "abc");
        assert_eq!(gate.approve_pending(now), Ok(()));
        assert_eq!(gate.status(), DiagnosticStatus::Approved);
        assert!(gate.pending_proposal().is_none());
        let result = DiagnosticResult { utf8_bytes: 3 };
        assert_eq!(gate.evaluate(now, &frame), Ok(result));
        assert_eq!(gate.status(), DiagnosticStatus::Completed(result));
        assert_eq!(gate.evaluate(now, &frame), Err(DiagnosticError::Denied));
        assert_eq!(gate.approve_pending(now), Err(DiagnosticError::Denied));
        gate.revoke();
        assert_eq!(gate.status(), DiagnosticStatus::Completed(result));
    }

    #[test]
    fn premature_evaluation_is_terminal() {
        let now = Instant::now();
        let frame = request("task-1", COUNT_UTF8_BYTES, "abc");
        let mut gate = DiagnosticGate::propose(DiagnosticProposal::parse(&frame).unwrap());
        assert_eq!(gate.evaluate(now, &frame), Err(DiagnosticError::Denied));
        let rejected = DiagnosticStatus::Rejected(DiagnosticError::Denied);
        assert_eq!(gate.status(), rejected);
        assert!(gate.pending_proposal().is_none());
        assert_eq!(gate.approve_pending(now), Err(DiagnosticError::Denied));
        gate.revoke();
        assert_eq!(gate.status(), rejected);
    }

    #[test]
    fn repeated_approval_does_not_renew_deadline() {
        let now = Instant::now();
        let frame = request("task-1", COUNT_UTF8_BYTES, "abc");
        let mut gate = DiagnosticGate::propose(DiagnosticProposal::parse(&frame).unwrap());
        gate.approve_pending(now).unwrap();
        let deadline = now + DIAGNOSTIC_APPROVAL_LIFETIME;
        assert_eq!(gate.approve_pending(deadline), Err(DiagnosticError::Denied));
        assert_eq!(
            gate.evaluate(deadline, &frame),
            Err(DiagnosticError::ApprovalExpired)
        );
        let rejected = DiagnosticStatus::Rejected(DiagnosticError::ApprovalExpired);
        assert_eq!(gate.status(), rejected);
        assert_eq!(gate.evaluate(now, &frame), Err(DiagnosticError::Denied));
        assert_eq!(gate.status(), rejected);
    }

    #[test]
    fn revoked_proposal_cannot_be_approved() {
        let now = Instant::now();
        let frame = request("task-1", COUNT_UTF8_BYTES, "abc");
        let mut gate = DiagnosticGate::propose(DiagnosticProposal::parse(&frame).unwrap());
        gate.revoke();
        assert_eq!(gate.status(), DiagnosticStatus::Revoked);
        assert!(gate.pending_proposal().is_none());
        assert_eq!(gate.approve_pending(now), Err(DiagnosticError::Denied));
        assert_eq!(gate.evaluate(now, &frame), Err(DiagnosticError::Denied));
        assert_eq!(gate.status(), DiagnosticStatus::Revoked);
    }

    #[test]
    fn explicit_revoke_is_terminal() {
        let now = Instant::now();
        let frame = request("task-1", COUNT_UTF8_BYTES, "abc");
        let mut gate = approved(&frame, now);
        gate.revoke();
        assert_eq!(gate.evaluate(now, &frame), Err(DiagnosticError::Denied));
    }

    #[test]
    fn ledger_retains_terminal_ids_without_reapproval() {
        let now = Instant::now();
        let frame = request("task-1", COUNT_UTF8_BYTES, "abc");
        let mut ledger = DiagnosticLedger::default();
        let id = ledger
            .submit(DiagnosticProposal::parse(&frame).unwrap())
            .unwrap();
        assert_eq!(ledger.status(&id), Some(DiagnosticStatus::Proposed));
        assert_eq!(ledger.pending_proposal(&id).unwrap().input(), "abc");
        ledger.approve(&id, now).unwrap();
        let result = DiagnosticResult { utf8_bytes: 3 };
        assert_eq!(ledger.evaluate(&id, now, &frame), Ok(result));
        assert_eq!(
            ledger.status(&id),
            Some(DiagnosticStatus::Completed(result))
        );
        assert!(ledger.pending_proposal(&id).is_none());
        let duplicate = DiagnosticProposal::parse(&frame).unwrap();
        assert_eq!(
            ledger.submit(duplicate),
            Err(DiagnosticLedgerError::DuplicateRequest)
        );
        let denied = DiagnosticLedgerError::Policy(DiagnosticError::Denied);
        assert_eq!(ledger.approve(&id, now), Err(denied));
        assert_eq!(ledger.evaluate(&id, now, &frame), Err(denied));
        ledger.revoke(&id).unwrap();
        assert_eq!(
            ledger.status(&id),
            Some(DiagnosticStatus::Completed(result))
        );
    }

    #[test]
    fn ledger_mismatched_request_consumes_only_selected_approval() {
        let now = Instant::now();
        let first = request("task-1", COUNT_UTF8_BYTES, "abc");
        let second = request("task-2", COUNT_UTF8_BYTES, "abc");
        let mut ledger = DiagnosticLedger::default();
        let a = ledger
            .submit(DiagnosticProposal::parse(&first).unwrap())
            .unwrap();
        let b = ledger
            .submit(DiagnosticProposal::parse(&second).unwrap())
            .unwrap();
        ledger.approve(&a, now).unwrap();
        ledger.approve(&b, now).unwrap();
        let mismatch = DiagnosticError::ApprovalMismatch;
        assert_eq!(
            ledger.evaluate(&a, now, &second),
            Err(DiagnosticLedgerError::Policy(mismatch))
        );
        assert_eq!(
            ledger.status(&a),
            Some(DiagnosticStatus::Rejected(mismatch))
        );
        assert_eq!(ledger.status(&b), Some(DiagnosticStatus::Approved));
        assert_eq!(
            ledger.evaluate(&b, now, &second),
            Ok(DiagnosticResult { utf8_bytes: 3 })
        );
    }

    #[test]
    fn ledger_capacity_retains_revoked_ids() {
        let mut ledger = DiagnosticLedger::default();
        assert!(ledger.is_empty());
        for index in 0..MAX_DIAGNOSTIC_TASKS {
            let frame = request(&format!("task-{index}"), COUNT_UTF8_BYTES, "");
            let proposal = DiagnosticProposal::parse(&frame).unwrap();
            let id = ledger.submit(proposal).unwrap();
            ledger.revoke(&id).unwrap();
            assert_eq!(ledger.status(&id), Some(DiagnosticStatus::Revoked));
        }
        assert_eq!(ledger.len(), MAX_DIAGNOSTIC_TASKS);
        let duplicate = request("task-0", COUNT_UTF8_BYTES, "changed");
        let proposal = DiagnosticProposal::parse(&duplicate).unwrap();
        assert_eq!(
            ledger.submit(proposal),
            Err(DiagnosticLedgerError::DuplicateRequest)
        );
        let fresh = request("fresh", COUNT_UTF8_BYTES, "");
        let proposal = DiagnosticProposal::parse(&fresh).unwrap();
        assert_eq!(
            ledger.submit(proposal),
            Err(DiagnosticLedgerError::CapacityExhausted)
        );
        assert_eq!(ledger.len(), MAX_DIAGNOSTIC_TASKS);
    }

    #[test]
    fn ledger_unknown_request_never_creates_an_entry() {
        let mut ledger = DiagnosticLedger::default();
        let id = RequestId::parse("unknown").unwrap();
        let now = Instant::now();
        let unknown = DiagnosticLedgerError::UnknownRequest;
        assert_eq!(ledger.status(&id), None);
        assert_eq!(ledger.approve(&id, now), Err(unknown));
        assert_eq!(ledger.evaluate(&id, now, &[]), Err(unknown));
        assert_eq!(ledger.revoke(&id), Err(unknown));
        assert!(ledger.is_empty());
    }

    #[test]
    fn checkpoint_recovery_never_restores_approval_or_payload() {
        let now = Instant::now();
        let frame = request("task-b", COUNT_UTF8_BYTES, "private-input");
        let mut ledger = DiagnosticLedger::default();
        let id = ledger
            .submit(DiagnosticProposal::parse(&frame).unwrap())
            .unwrap();
        ledger.approve(&id, now).unwrap();
        let other = request("task-a", COUNT_UTF8_BYTES, "other-input");
        let other = ledger
            .submit(DiagnosticProposal::parse(&other).unwrap())
            .unwrap();
        ledger.revoke(&other).unwrap();
        let checkpoint = ledger.checkpoint_ids();
        assert_eq!(
            checkpoint,
            format!("{CHECKPOINT_HEADER}\n2\ntask-a\ntask-b\n")
        );
        assert!(!checkpoint.contains("private-input"));
        let mut recovered = DiagnosticLedger::recover_ids(checkpoint.as_bytes()).unwrap();
        assert_eq!(recovered.checkpoint_ids(), checkpoint);
        for id in [&id, &other] {
            assert_eq!(recovered.status(id), Some(DiagnosticStatus::Recovered));
            assert!(recovered.pending_proposal(id).is_none());
            let denied = DiagnosticLedgerError::Policy(DiagnosticError::Denied);
            assert_eq!(recovered.approve(id, now), Err(denied));
            assert_eq!(recovered.evaluate(id, now, &frame), Err(denied));
            recovered.revoke(id).unwrap();
            assert_eq!(recovered.status(id), Some(DiagnosticStatus::Recovered));
        }
        let proposal = DiagnosticProposal::parse(&frame).unwrap();
        assert_eq!(
            recovered.submit(proposal),
            Err(DiagnosticLedgerError::DuplicateRequest)
        );
    }

    #[test]
    fn checkpoint_rejects_malformed_or_partial_records() {
        for body in [
            "01\na\n",
            "2\na\n",
            "1\na",
            "1\na\nb\n",
            "2\na\na\n",
            "2\nb\na\n",
            "1\n../a\n",
            "0\n\n",
        ] {
            let checkpoint = format!("{CHECKPOINT_HEADER}\n{body}");
            assert!(DiagnosticLedger::recover_ids(checkpoint.as_bytes()).is_err());
        }
        assert!(DiagnosticLedger::recover_ids(b"UNKNOWN/2\n0\n").is_err());
        assert!(DiagnosticLedger::recover_ids(&[0xff]).is_err());
        let oversized = vec![0; MAX_CHECKPOINT_BYTES + 1];
        assert!(matches!(
            DiagnosticLedger::recover_ids(&oversized),
            Err(CheckpointError::Oversized)
        ));
        let excess = format!("{CHECKPOINT_HEADER}\n{}\n", MAX_DIAGNOSTIC_TASKS + 1);
        assert!(matches!(
            DiagnosticLedger::recover_ids(excess.as_bytes()),
            Err(CheckpointError::CapacityExhausted)
        ));
    }

    #[test]
    fn empty_checkpoint_round_trip() {
        let checkpoint = DiagnosticLedger::default().checkpoint_ids();
        let recovered = DiagnosticLedger::recover_ids(checkpoint.as_bytes()).unwrap();
        assert!(recovered.is_empty());
        assert_eq!(recovered.checkpoint_ids(), checkpoint);
    }
}
