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
use std::time::{Duration, Instant};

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
}
