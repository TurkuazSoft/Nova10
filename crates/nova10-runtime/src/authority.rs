// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/authority.rs
// Amac: Mevcut goal authority kapsam kurallarini native runtime'a tasimak
// Modul - Rust
// Version: 0.1.2
// Aciklama: Trusted host snapshot icin saf kapsam degerlendirmesi
// Bagimli Oldugu Katman: Runtime | Core

//! Policy evaluation only. Inputs must originate from the trusted host's
//! durable records, not a worker or model. Eligibility is not a grant,
//! authentication proof, durable claim, or permission to perform an effect.

use nova10_core::RequestId;
use std::{collections::BTreeSet, time::SystemTime};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum EnvelopeStatus {
    Active,
    Expired,
    Revoked,
    Superseded,
}

pub struct EnvelopeSnapshot<'a> {
    pub envelope_id: &'a RequestId,
    pub goal_id: &'a RequestId,
    pub status: EnvelopeStatus,
    pub issued_at: SystemTime,
    pub expires_at: SystemTime,
    pub capabilities: &'a BTreeSet<String>,
    pub resources: &'a BTreeSet<String>,
    pub risk_ceiling: u32,
}

pub struct ActionScope<'a> {
    pub envelope_id: &'a RequestId,
    pub goal_id: &'a RequestId,
    pub capability: &'a str,
    pub resource: &'a str,
    pub risk_level: u32,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ScopeAssessment {
    Eligible,
    Denied(ScopeDenial),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ScopeDenial {
    GoalMismatch,
    EnvelopeMismatch,
    EnvelopeNotActive,
    EnvelopeTimeInvalid,
    EnvelopeExpired,
    CapabilityOutOfScope,
    ResourceOutOfScope,
    RiskCeilingExceeded,
}

// @dev-id NOVA10-RUNTIME-AUTHORITY-001
// @purpose Durable grant ve action scope arasindaki iliskiyi degerlendirir.
// @reason Python proposal'i tek basina native execution yetkisi veremez.
// @contract Exact matching; trusted host time; no grant, I/O or side effect.
pub fn assess_scope(
    envelope: &EnvelopeSnapshot<'_>,
    action: &ActionScope<'_>,
    now: SystemTime,
) -> ScopeAssessment {
    use ScopeAssessment::{Denied, Eligible};

    if action.goal_id != envelope.goal_id {
        return Denied(ScopeDenial::GoalMismatch);
    }
    if action.envelope_id != envelope.envelope_id {
        return Denied(ScopeDenial::EnvelopeMismatch);
    }
    if envelope.status != EnvelopeStatus::Active {
        return Denied(ScopeDenial::EnvelopeNotActive);
    }
    if envelope.issued_at >= envelope.expires_at || now < envelope.issued_at {
        return Denied(ScopeDenial::EnvelopeTimeInvalid);
    }
    if now >= envelope.expires_at {
        return Denied(ScopeDenial::EnvelopeExpired);
    }
    if action.capability.is_empty() || !envelope.capabilities.contains(action.capability) {
        return Denied(ScopeDenial::CapabilityOutOfScope);
    }
    if action.resource.is_empty() || !envelope.resources.contains(action.resource) {
        return Denied(ScopeDenial::ResourceOutOfScope);
    }
    if action.risk_level > envelope.risk_ceiling {
        return Denied(ScopeDenial::RiskCeilingExceeded);
    }
    Eligible
}

/// Diagnostic view of a primary claim, not a claim or identity proof.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ClaimObservation {
    Unclaimed,
    ClaimedCurrent,
    ClaimedExpired,
    InconsistentLease,
    OtherState,
}

// @dev-id NOVA10-RUNTIME-AUTHORITY-002
// @purpose Durable primary claim lease durumunu gozetim icin siniflandirir.
// @reason Scope eligibility tek basina worker ownership anlamina gelmez.
// @contract No mutation, worker authentication, lease renewal or execution grant.
pub fn observe_primary_claim(
    state: &str,
    owner_present: bool,
    owner_valid: bool,
    expires_at: Option<SystemTime>,
    now: SystemTime,
) -> ClaimObservation {
    match state {
        "PLANNED" | "RETRY_WAIT" => {
            if !owner_present && expires_at.is_none() {
                ClaimObservation::Unclaimed
            } else {
                ClaimObservation::InconsistentLease
            }
        }
        "CLAIMED" => match expires_at {
            Some(expiry) if owner_present && owner_valid && expiry > now => {
                ClaimObservation::ClaimedCurrent
            }
            Some(_) if owner_present && owner_valid => ClaimObservation::ClaimedExpired,
            _ => ClaimObservation::InconsistentLease,
        },
        _ => ClaimObservation::OtherState,
    }
}

/// Non-secret durable assignment projection. These links are not OS custody.
pub struct AssignmentSnapshot<'a> {
    pub envelope_id: &'a str,
    pub state: &'a str,
    pub expires_at: SystemTime,
    pub worker_state: &'a str,
    pub desired_state: &'a str,
    pub worker_identity_present: bool,
    pub claim_owner_matches: bool,
    pub resource_links_match: bool,
    pub resource_required: bool,
    pub scheduler_links_match: bool,
    pub resource_expires_at: Option<SystemTime>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AssignmentObservation {
    Missing,
    Ambiguous,
    GoalInactive,
    EnvelopeMismatch,
    AssignmentExpired,
    AwaitingAcknowledgement,
    WorkerUnavailable,
    ResourceMismatch,
    ResourceExpired,
    SchedulerMismatch,
    ClaimOwnerMismatch,
    Consistent,
}

// @dev-id NOVA10-RUNTIME-AUTHORITY-003
// @purpose Correlate an action with its current durable assignment and reservation.
// @contract Read-only diagnostic; even Consistent is not native session admission.
pub fn observe_assignment(
    goal_state: &str,
    envelope_id: &RequestId,
    action_state: &str,
    count: u32,
    assignment: Option<&AssignmentSnapshot<'_>>,
    now: SystemTime,
) -> AssignmentObservation {
    use AssignmentObservation::*;
    let current = match (count, assignment) {
        (0, None) => return Missing,
        (1, Some(current)) => current,
        _ => return Ambiguous,
    };
    if !matches!(goal_state, "READY" | "RECOVERING" | "RUNNING") {
        return GoalInactive;
    }
    if current.envelope_id != envelope_id.as_str() {
        return EnvelopeMismatch;
    }
    if current.expires_at <= now {
        return AssignmentExpired;
    }
    if !matches!(current.state, "ACKNOWLEDGED" | "RUNNING") {
        return AwaitingAcknowledgement;
    }
    if current.worker_state != "RUNNING"
        || current.desired_state != "RUNNING"
        || !current.worker_identity_present
    {
        return WorkerUnavailable;
    }
    if !current.resource_links_match {
        return ResourceMismatch;
    }
    match (current.resource_required, current.resource_expires_at) {
        (true, Some(expiry)) if expiry > now => {}
        (true, Some(_)) => return ResourceExpired,
        (false, None) => {}
        _ => return ResourceMismatch,
    }
    if !current.scheduler_links_match {
        return SchedulerMismatch;
    }
    if matches!(action_state, "CLAIMED" | "IN_FLIGHT") && !current.claim_owner_matches {
        return ClaimOwnerMismatch;
    }
    Consistent
}

#[cfg(test)]
mod assignment_tests {
    use super::*;
    use std::time::{Duration, UNIX_EPOCH};

    fn snapshot(now: SystemTime) -> AssignmentSnapshot<'static> {
        AssignmentSnapshot {
            envelope_id: "envelope",
            state: "ACKNOWLEDGED",
            expires_at: now + Duration::from_secs(10),
            worker_state: "RUNNING",
            desired_state: "RUNNING",
            worker_identity_present: true,
            claim_owner_matches: true,
            resource_links_match: true,
            resource_required: true,
            scheduler_links_match: true,
            resource_expires_at: Some(now + Duration::from_secs(5)),
        }
    }

    #[test]
    fn assignment_links_are_checked_without_granting_execution() {
        let now = UNIX_EPOCH + Duration::from_secs(100);
        let envelope = RequestId::parse("envelope").unwrap();
        let observe = |item: &AssignmentSnapshot<'_>| {
            observe_assignment("RUNNING", &envelope, "CLAIMED", 1, Some(item), now)
        };
        let mut item = snapshot(now);
        assert_eq!(observe(&item), AssignmentObservation::Consistent);
        item.claim_owner_matches = false;
        assert_eq!(observe(&item), AssignmentObservation::ClaimOwnerMismatch);
        item.claim_owner_matches = true;
        item.scheduler_links_match = false;
        assert_eq!(observe(&item), AssignmentObservation::SchedulerMismatch);
        item.scheduler_links_match = true;
        item.resource_expires_at = Some(now);
        assert_eq!(observe(&item), AssignmentObservation::ResourceExpired);
        item.resource_required = false;
        item.resource_expires_at = None;
        assert_eq!(observe(&item), AssignmentObservation::Consistent);
        item.resource_links_match = false;
        assert_eq!(observe(&item), AssignmentObservation::ResourceMismatch);
        item = snapshot(now);
        item.worker_identity_present = false;
        assert_eq!(observe(&item), AssignmentObservation::WorkerUnavailable);
        item = snapshot(now);
        item.state = "ASSIGNED";
        assert_eq!(
            observe(&item),
            AssignmentObservation::AwaitingAcknowledgement
        );
        item = snapshot(now);
        item.expires_at = now;
        assert_eq!(observe(&item), AssignmentObservation::AssignmentExpired);
        item = snapshot(now);
        item.envelope_id = "other";
        assert_eq!(observe(&item), AssignmentObservation::EnvelopeMismatch);
    }

    #[test]
    fn absent_ambiguous_and_inactive_assignments_are_distinguished() {
        let now = UNIX_EPOCH;
        let envelope = RequestId::parse("envelope").unwrap();
        let item = snapshot(now);
        assert_eq!(
            observe_assignment("READY", &envelope, "PLANNED", 0, None, now),
            AssignmentObservation::Missing
        );
        assert_eq!(
            observe_assignment("READY", &envelope, "PLANNED", 2, None, now),
            AssignmentObservation::Ambiguous
        );
        assert_eq!(
            observe_assignment("CANCELLED", &envelope, "PLANNED", 1, Some(&item), now),
            AssignmentObservation::GoalInactive
        );
    }
}
