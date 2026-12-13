// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/authority.rs
// Amac: Mevcut goal authority kapsam kurallarini native runtime'a tasimak
// Modul - Rust
// Version: 0.1.1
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
