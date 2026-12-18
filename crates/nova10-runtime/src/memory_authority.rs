// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/memory_authority.rs
// Amac: Native hafiza disclosure kapsam uygunlugu
// Modul - Rust
// Version: 0.1.0
// Aciklama: Tam kimlik, hedef, payload ve kayit revizyonu eslestirmesi
// Bagimli Oldugu Katman: Runtime | Authority

//! Policy evaluation for trusted host snapshots, not an issuer or credential.
//! No process proof, action grant, or model output may substitute for an
//! independently authorized current memory disclosure grant.

use crate::authority::EnvelopeStatus;
use std::{collections::BTreeSet, time::SystemTime};

pub const MAX_DISCLOSURE_RECORDS: usize = 20;

#[derive(Clone, Copy, PartialEq, Eq)]
pub struct MemoryRecordBinding<'a> {
    pub record_id: &'a str,
    pub revision: u64,
    pub content_sha256: &'a str,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub struct MemoryDisclosureBinding<'a> {
    pub principal_id: &'a str,
    pub project_id: &'a str,
    pub session_id: &'a str,
    pub request_id: &'a str,
    pub goal_id: &'a str,
    /// Digest of the trusted host's canonical provider identity and endpoint.
    pub target_sha256: &'a str,
    /// Digest of the exact outbound memory fragment, not a model-provided hash.
    pub payload_sha256: &'a str,
    pub records: &'a [MemoryRecordBinding<'a>],
}

pub struct MemoryDisclosureSnapshot<'a> {
    pub grant_id: &'a str,
    pub status: EnvelopeStatus,
    pub issued_at: SystemTime,
    pub expires_at: SystemTime,
    /// Current policy revision changes on revocation or scope changes.
    pub policy_revision: u64,
    pub binding: MemoryDisclosureBinding<'a>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MemoryDisclosureDenial {
    GrantMissing,
    GrantInvalid,
    GrantInactive,
    GrantTimeInvalid,
    GrantExpired,
    PolicyStale,
    BindingInvalid,
    BindingMismatch,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MemoryDisclosureAssessment {
    Eligible,
    Denied(MemoryDisclosureDenial),
}

fn valid_id(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 128
        && value
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-' | b'.'))
}

fn valid_digest(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn valid_binding(binding: &MemoryDisclosureBinding<'_>) -> bool {
    if ![
        binding.principal_id,
        binding.project_id,
        binding.session_id,
        binding.request_id,
        binding.goal_id,
    ]
    .into_iter()
    .all(valid_id)
        || !valid_digest(binding.target_sha256)
        || !valid_digest(binding.payload_sha256)
        || binding.records.is_empty()
        || binding.records.len() > MAX_DISCLOSURE_RECORDS
    {
        return false;
    }
    let mut seen = BTreeSet::new();
    binding.records.iter().all(|record| {
        valid_id(record.record_id)
            && (1..i64::MAX as u64).contains(&record.revision)
            && valid_digest(record.content_sha256)
            && seen.insert(record.record_id)
    })
}

// @dev-id NOVA10-PROJECTMEM-NATIVE-001
// @purpose Evaluate exact current disclosure scope using host-owned state.
// @contract Eligible is not a grant, token, authentication or transport call.
pub fn assess_memory_disclosure(
    grant: Option<&MemoryDisclosureSnapshot<'_>>,
    requested: &MemoryDisclosureBinding<'_>,
    current_policy_revision: u64,
    now: SystemTime,
) -> MemoryDisclosureAssessment {
    use MemoryDisclosureAssessment::{Denied, Eligible};
    use MemoryDisclosureDenial::*;

    let Some(grant) = grant else {
        return Denied(GrantMissing);
    };
    if !valid_id(grant.grant_id) || grant.policy_revision == 0 {
        return Denied(GrantInvalid);
    }
    if grant.status != EnvelopeStatus::Active {
        return Denied(GrantInactive);
    }
    if grant.issued_at >= grant.expires_at || now < grant.issued_at {
        return Denied(GrantTimeInvalid);
    }
    if now >= grant.expires_at {
        return Denied(GrantExpired);
    }
    if current_policy_revision == 0 || current_policy_revision != grant.policy_revision {
        return Denied(PolicyStale);
    }
    if !valid_binding(requested) || !valid_binding(&grant.binding) {
        return Denied(BindingInvalid);
    }
    if requested != &grant.binding {
        return Denied(BindingMismatch);
    }
    Eligible
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{Duration, UNIX_EPOCH};

    const A: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const B: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
    const RECORDS: [MemoryRecordBinding<'_>; 1] = [MemoryRecordBinding {
        record_id: "named.aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        revision: 1,
        content_sha256: A,
    }];

    fn binding<'a>(records: &'a [MemoryRecordBinding<'a>]) -> MemoryDisclosureBinding<'a> {
        MemoryDisclosureBinding {
            principal_id: "principal-a",
            project_id: "project-a",
            session_id: "session-a",
            request_id: "request-a",
            goal_id: "goal-a",
            target_sha256: A,
            payload_sha256: B,
            records,
        }
    }

    fn grant(now: SystemTime) -> MemoryDisclosureSnapshot<'static> {
        MemoryDisclosureSnapshot {
            grant_id: "grant-a",
            status: EnvelopeStatus::Active,
            issued_at: now,
            expires_at: now + Duration::from_secs(20),
            policy_revision: 2,
            binding: binding(&RECORDS),
        }
    }

    #[test]
    fn exact_current_grant_only() {
        let now = UNIX_EPOCH + Duration::from_secs(100);
        let grant = grant(now);
        let request = binding(&RECORDS);
        assert_eq!(
            assess_memory_disclosure(None, &request, 2, now),
            MemoryDisclosureAssessment::Denied(MemoryDisclosureDenial::GrantMissing)
        );
        assert_eq!(
            assess_memory_disclosure(Some(&grant), &request, 2, now),
            MemoryDisclosureAssessment::Eligible
        );
    }

    #[test]
    fn rejects_rebinding_every_scope_field() {
        let now = UNIX_EPOCH;
        let grant = grant(now);
        let request = binding(&RECORDS);
        for changed in [
            MemoryDisclosureBinding {
                principal_id: "other",
                ..request
            },
            MemoryDisclosureBinding {
                project_id: "other",
                ..request
            },
            MemoryDisclosureBinding {
                session_id: "other",
                ..request
            },
            MemoryDisclosureBinding {
                request_id: "other",
                ..request
            },
            MemoryDisclosureBinding {
                goal_id: "other",
                ..request
            },
            MemoryDisclosureBinding {
                target_sha256: B,
                ..request
            },
            MemoryDisclosureBinding {
                payload_sha256: A,
                ..request
            },
        ] {
            assert_eq!(
                assess_memory_disclosure(Some(&grant), &changed, 2, now),
                MemoryDisclosureAssessment::Denied(MemoryDisclosureDenial::BindingMismatch)
            );
        }
    }

    #[test]
    fn rejects_changed_record_revision_and_content() {
        let now = UNIX_EPOCH;
        let grant = grant(now);
        let old = RECORDS[0];
        for change in [
            MemoryRecordBinding {
                record_id: "other",
                ..old
            },
            MemoryRecordBinding { revision: 2, ..old },
            MemoryRecordBinding {
                content_sha256: B,
                ..old
            },
        ] {
            let records = [change];
            assert_eq!(
                assess_memory_disclosure(Some(&grant), &binding(&records), 2, now),
                MemoryDisclosureAssessment::Denied(MemoryDisclosureDenial::BindingMismatch)
            );
        }
    }

    #[test]
    fn rejects_expired_revoked_and_stale_grants() {
        let now = UNIX_EPOCH + Duration::from_secs(100);
        let mut grant = grant(now);
        let request = binding(&RECORDS);
        assert_eq!(
            assess_memory_disclosure(Some(&grant), &request, 3, now),
            MemoryDisclosureAssessment::Denied(MemoryDisclosureDenial::PolicyStale)
        );
        assert_eq!(
            assess_memory_disclosure(Some(&grant), &request, 2, grant.expires_at),
            MemoryDisclosureAssessment::Denied(MemoryDisclosureDenial::GrantExpired)
        );
        assert_eq!(
            assess_memory_disclosure(Some(&grant), &request, 2, UNIX_EPOCH),
            MemoryDisclosureAssessment::Denied(MemoryDisclosureDenial::GrantTimeInvalid)
        );
        grant.status = EnvelopeStatus::Revoked;
        assert_eq!(
            assess_memory_disclosure(Some(&grant), &request, 2, now),
            MemoryDisclosureAssessment::Denied(MemoryDisclosureDenial::GrantInactive)
        );
    }

    #[test]
    fn rejects_empty_duplicate_oversize_and_invalid_bindings() {
        let now = UNIX_EPOCH;
        let grant = grant(now);
        let duplicate = [RECORDS[0]; 2];
        let oversize = [RECORDS[0]; MAX_DISCLOSURE_RECORDS + 1];
        let bad = [MemoryRecordBinding {
            revision: 0,
            ..RECORDS[0]
        }];
        for records in [&[][..], &duplicate[..], &oversize[..], &bad[..]] {
            assert_eq!(
                assess_memory_disclosure(Some(&grant), &binding(records), 2, now),
                MemoryDisclosureAssessment::Denied(MemoryDisclosureDenial::BindingInvalid)
            );
        }
        let invalid = MemoryDisclosureBinding {
            target_sha256: "not-a-digest",
            ..binding(&RECORDS)
        };
        assert_eq!(
            assess_memory_disclosure(Some(&grant), &invalid, 2, now),
            MemoryDisclosureAssessment::Denied(MemoryDisclosureDenial::BindingInvalid)
        );
    }
}
