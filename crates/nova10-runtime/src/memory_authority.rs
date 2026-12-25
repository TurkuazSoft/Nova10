// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/memory_authority.rs
// Amac: Native hafiza disclosure kapsam uygunlugu
// Modul - Rust
// Version: 0.5.0
// Aciklama: Tam kimlik, hedef, payload ve kayit revizyonu eslestirmesi
// Bagimli Oldugu Katman: Runtime | Authority

//! Policy evaluation for trusted host snapshots, not an issuer or credential.
//! No process proof, action grant, or model output may substitute for an
//! independently authorized current memory disclosure grant.

use crate::authority::EnvelopeStatus;
use std::{
    collections::{BTreeMap, BTreeSet},
    time::SystemTime,
};

#[cfg(any(test, feature = "experimental-auth"))]
pub mod custody;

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
    pub membership_revision: u64,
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
        || !(1..i64::MAX as u64).contains(&binding.membership_revision)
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

/// A host-owned, bounded consent session. Not a peer authentication mechanism,
/// persistent grant store, or externally exposed API.
pub struct MemoryDisclosureSession {
    principal_id: String,
    project_id: String,
    session_id: String,
    policy_revision: u64,
    last_tick: SystemTime,
    closed: bool,
    entries: BTreeMap<String, DisclosureEntry>,
}

const MAX_SESSION_REQUESTS: usize = 256;
const MAX_GRANT_LIFETIME: std::time::Duration = std::time::Duration::from_secs(300);

#[derive(Clone, Copy, PartialEq, Eq)]
enum DisclosurePhase {
    Ready,
    InFlight,
    Terminal,
}

struct DisclosureEntry {
    grant: OwnedDisclosureGrant,
    phase: DisclosurePhase,
}

/// Only validated binding metadata is copied, never the underlying memory text.
/// Ownership allows the source IPC buffer to be dropped after admission.
struct OwnedDisclosureGrant {
    grant_id: String,
    status: EnvelopeStatus,
    issued_at: SystemTime,
    expires_at: SystemTime,
    policy_revision: u64,
    principal_id: String,
    project_id: String,
    session_id: String,
    request_id: String,
    goal_id: String,
    target_sha256: String,
    payload_sha256: String,
    membership_revision: u64,
    records: Vec<(String, u64, String)>,
}

impl OwnedDisclosureGrant {
    fn from_validated(grant: MemoryDisclosureSnapshot<'_>) -> Self {
        let binding = grant.binding;
        Self {
            grant_id: grant.grant_id.to_owned(),
            status: grant.status,
            issued_at: grant.issued_at,
            expires_at: grant.expires_at,
            policy_revision: grant.policy_revision,
            principal_id: binding.principal_id.to_owned(),
            project_id: binding.project_id.to_owned(),
            session_id: binding.session_id.to_owned(),
            request_id: binding.request_id.to_owned(),
            goal_id: binding.goal_id.to_owned(),
            target_sha256: binding.target_sha256.to_owned(),
            payload_sha256: binding.payload_sha256.to_owned(),
            membership_revision: binding.membership_revision,
            records: binding
                .records
                .iter()
                .map(|record| {
                    (
                        record.record_id.to_owned(),
                        record.revision,
                        record.content_sha256.to_owned(),
                    )
                })
                .collect(),
        }
    }

    fn assess(
        &self,
        requested: &MemoryDisclosureBinding<'_>,
        policy_revision: u64,
        now: SystemTime,
    ) -> MemoryDisclosureAssessment {
        let records: Vec<_> = self
            .records
            .iter()
            .map(
                |(record_id, revision, content_sha256)| MemoryRecordBinding {
                    record_id,
                    revision: *revision,
                    content_sha256,
                },
            )
            .collect();
        let snapshot = MemoryDisclosureSnapshot {
            grant_id: &self.grant_id,
            status: self.status,
            issued_at: self.issued_at,
            expires_at: self.expires_at,
            policy_revision: self.policy_revision,
            binding: MemoryDisclosureBinding {
                principal_id: &self.principal_id,
                project_id: &self.project_id,
                session_id: &self.session_id,
                request_id: &self.request_id,
                goal_id: &self.goal_id,
                target_sha256: &self.target_sha256,
                payload_sha256: &self.payload_sha256,
                membership_revision: self.membership_revision,
                records: &records,
            },
        };
        assess_memory_disclosure(Some(&snapshot), requested, policy_revision, now)
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MemorySessionDenial {
    InvalidSession,
    Closed,
    ClockRegression,
    ScopeMismatch,
    Duplicate,
    Capacity,
    WrongPhase,
    Policy(MemoryDisclosureDenial),
}

impl MemoryDisclosureSession {
    /// The caller must independently authenticate the principal and establish
    /// project membership. Creating this state does not establish either.
    pub fn new(
        principal_id: &str,
        project_id: &str,
        session_id: &str,
        policy_revision: u64,
        now: SystemTime,
    ) -> Result<Self, MemorySessionDenial> {
        if ![principal_id, project_id, session_id]
            .into_iter()
            .all(valid_id)
            || policy_revision == 0
        {
            return Err(MemorySessionDenial::InvalidSession);
        }
        Ok(Self {
            principal_id: principal_id.to_owned(),
            project_id: project_id.to_owned(),
            session_id: session_id.to_owned(),
            policy_revision,
            last_tick: now,
            closed: false,
            entries: BTreeMap::new(),
        })
    }

    pub fn close(&mut self) {
        self.closed = true;
        self.entries.clear();
    }

    /// Any policy change invalidates this session, including pending responses.
    /// Reopening requires a fresh, independently authenticated session ID.
    pub fn observe_policy_revision(&mut self, revision: u64) {
        if revision != self.policy_revision {
            self.close();
        }
    }

    fn tick(&mut self, now: SystemTime) -> Result<(), MemorySessionDenial> {
        if self.closed {
            return Err(MemorySessionDenial::Closed);
        }
        if now < self.last_tick {
            self.close();
            return Err(MemorySessionDenial::ClockRegression);
        }
        self.last_tick = now;
        Ok(())
    }

    fn check_scope(
        &self,
        binding: &MemoryDisclosureBinding<'_>,
    ) -> Result<(), MemorySessionDenial> {
        if binding.principal_id != self.principal_id
            || binding.project_id != self.project_id
            || binding.session_id != self.session_id
        {
            return Err(MemorySessionDenial::ScopeMismatch);
        }
        Ok(())
    }

    // @dev-id NOVA10-PROJECTMEM-NATIVE-002
    // @purpose Admit an independently approved exact grant once per live session.
    // @contract The caller is the trusted consent authority, never a worker/model.
    pub fn admit(
        &mut self,
        grant: MemoryDisclosureSnapshot<'_>,
        now: SystemTime,
    ) -> Result<(), MemorySessionDenial> {
        self.tick(now)?;
        self.check_scope(&grant.binding)?;
        if !grant
            .expires_at
            .duration_since(grant.issued_at)
            .is_ok_and(|lifetime| lifetime <= MAX_GRANT_LIFETIME)
        {
            return Err(MemorySessionDenial::Policy(
                MemoryDisclosureDenial::GrantTimeInvalid,
            ));
        }
        match assess_memory_disclosure(Some(&grant), &grant.binding, self.policy_revision, now) {
            MemoryDisclosureAssessment::Eligible => {}
            MemoryDisclosureAssessment::Denied(reason) => {
                return Err(MemorySessionDenial::Policy(reason));
            }
        }
        if self.entries.contains_key(grant.binding.request_id)
            || self
                .entries
                .values()
                .any(|entry| entry.grant.grant_id == grant.grant_id)
        {
            return Err(MemorySessionDenial::Duplicate);
        }
        if self.entries.len() >= MAX_SESSION_REQUESTS {
            return Err(MemorySessionDenial::Capacity);
        }
        self.entries.insert(
            grant.binding.request_id.to_owned(),
            DisclosureEntry {
                grant: OwnedDisclosureGrant::from_validated(grant),
                phase: DisclosurePhase::Ready,
            },
        );
        Ok(())
    }

    fn check(
        &mut self,
        requested: &MemoryDisclosureBinding<'_>,
        now: SystemTime,
        phase: DisclosurePhase,
    ) -> Result<&mut DisclosureEntry, MemorySessionDenial> {
        self.tick(now)?;
        self.check_scope(requested)?;
        let entry =
            self.entries
                .get_mut(requested.request_id)
                .ok_or(MemorySessionDenial::Policy(
                    MemoryDisclosureDenial::GrantMissing,
                ))?;
        if entry.phase != phase {
            return Err(MemorySessionDenial::WrongPhase);
        }
        match entry.grant.assess(requested, self.policy_revision, now) {
            MemoryDisclosureAssessment::Eligible => Ok(entry),
            MemoryDisclosureAssessment::Denied(reason) => Err(MemorySessionDenial::Policy(reason)),
        }
    }

    pub fn preflight(
        &mut self,
        requested: &MemoryDisclosureBinding<'_>,
        now: SystemTime,
    ) -> Result<(), MemorySessionDenial> {
        self.check(requested, now, DisclosurePhase::Ready)
            .map(|_| ())
    }

    // @dev-id NOVA10-PROJECTMEM-NATIVE-003
    // @purpose Consume the single send opportunity before entering transport.
    // @contract Serialized &mut transition; no retry even if network fails.
    pub fn begin(
        &mut self,
        requested: &MemoryDisclosureBinding<'_>,
        now: SystemTime,
    ) -> Result<(), MemorySessionDenial> {
        self.check(requested, now, DisclosurePhase::Ready)?.phase = DisclosurePhase::InFlight;
        Ok(())
    }

    // @dev-id NOVA10-PROJECTMEM-NATIVE-004
    // @purpose Accept the corresponding response at most once while consent is current.
    // @contract Never reverses a disclosure already initiated.
    pub fn finish(
        &mut self,
        requested: &MemoryDisclosureBinding<'_>,
        now: SystemTime,
    ) -> Result<(), MemorySessionDenial> {
        self.check(requested, now, DisclosurePhase::InFlight)?.phase = DisclosurePhase::Terminal;
        Ok(())
    }

    /// Revoke or abandon a request without ever releasing its replay tombstone.
    pub fn revoke(&mut self, request_id: &str) {
        if let Some(entry) = self.entries.get_mut(request_id) {
            entry.phase = DisclosurePhase::Terminal;
        } else {
            // A consent revocation preceding admission must never be lost.
            // Closing prevents admitting that stale snapshot later.
            self.close();
        }
    }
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
            membership_revision: 1,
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
            MemoryDisclosureBinding {
                membership_revision: 3,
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
    fn session_consumes_send_and_response_once() {
        let now = UNIX_EPOCH;
        let mut session =
            MemoryDisclosureSession::new("principal-a", "project-a", "session-a", 2, now).unwrap();
        let request = binding(&RECORDS);
        assert_eq!(
            session.begin(&request, now),
            Err(MemorySessionDenial::Policy(
                MemoryDisclosureDenial::GrantMissing
            ))
        );
        session.admit(grant(now), now).unwrap();
        session.preflight(&request, now).unwrap();
        session.begin(&request, now).unwrap();
        assert_eq!(
            session.begin(&request, now),
            Err(MemorySessionDenial::WrongPhase)
        );
        session.finish(&request, now).unwrap();
        assert_eq!(
            session.finish(&request, now),
            Err(MemorySessionDenial::WrongPhase)
        );
        assert_eq!(
            session.admit(grant(now), now),
            Err(MemorySessionDenial::Duplicate)
        );
    }

    #[test]
    fn session_policy_and_revocation_invalidate_pending_response() {
        let now = UNIX_EPOCH;
        let request = binding(&RECORDS);
        let mut session =
            MemoryDisclosureSession::new("principal-a", "project-a", "session-a", 2, now).unwrap();
        session.admit(grant(now), now).unwrap();
        session.begin(&request, now).unwrap();
        session.revoke(request.request_id);
        assert_eq!(
            session.finish(&request, now),
            Err(MemorySessionDenial::WrongPhase)
        );
        session.observe_policy_revision(3);
        assert_eq!(
            session.preflight(&request, now),
            Err(MemorySessionDenial::Closed)
        );
    }

    #[test]
    fn session_denies_other_membership_clock_and_overlong_consent() {
        let now = UNIX_EPOCH + Duration::from_secs(1);
        let request = binding(&RECORDS);
        let mut session =
            MemoryDisclosureSession::new("principal-a", "project-a", "session-a", 2, now).unwrap();
        let mut other = grant(now);
        other.binding.project_id = "project-b";
        assert_eq!(
            session.admit(other, now),
            Err(MemorySessionDenial::ScopeMismatch)
        );
        let mut long = grant(now);
        long.expires_at = now + MAX_GRANT_LIFETIME + Duration::from_secs(1);
        assert_eq!(
            session.admit(long, now),
            Err(MemorySessionDenial::Policy(
                MemoryDisclosureDenial::GrantTimeInvalid
            ))
        );
        session.admit(grant(now), now).unwrap();
        assert_eq!(
            session.preflight(&request, UNIX_EPOCH),
            Err(MemorySessionDenial::ClockRegression)
        );
        assert_eq!(
            session.begin(&request, now),
            Err(MemorySessionDenial::Closed)
        );
    }

    #[test]
    fn session_rejects_expired_response_and_reused_grant_id() {
        let now = UNIX_EPOCH;
        let request = binding(&RECORDS);
        let mut session =
            MemoryDisclosureSession::new("principal-a", "project-a", "session-a", 2, now).unwrap();
        session.admit(grant(now), now).unwrap();
        let mut duplicate = grant(now);
        duplicate.binding.request_id = "request-b";
        assert_eq!(
            session.admit(duplicate, now),
            Err(MemorySessionDenial::Duplicate)
        );
        session.begin(&request, now).unwrap();
        assert_eq!(
            session.finish(&request, now + Duration::from_secs(20)),
            Err(MemorySessionDenial::Policy(
                MemoryDisclosureDenial::GrantExpired
            ))
        );
    }

    #[test]
    fn session_owns_admitted_metadata_after_input_is_dropped() {
        let now = UNIX_EPOCH;
        let mut session = {
            let principal = String::from("principal-a");
            MemoryDisclosureSession::new(&principal, "project-a", "session-a", 2, now).unwrap()
        };
        {
            let request_id = String::from("request-a");
            let record_id = RECORDS[0].record_id.to_owned();
            let records = [MemoryRecordBinding {
                record_id: &record_id,
                ..RECORDS[0]
            }];
            let source = MemoryDisclosureSnapshot {
                binding: MemoryDisclosureBinding {
                    request_id: &request_id,
                    ..binding(&records)
                },
                ..grant(now)
            };
            session.admit(source, now).unwrap();
        }
        let request = binding(&RECORDS);
        session.begin(&request, now).unwrap();
        session.finish(&request, now).unwrap();
    }

    #[test]
    fn unknown_revocation_closes_session_before_grant_admission() {
        let now = UNIX_EPOCH;
        let mut session =
            MemoryDisclosureSession::new("principal-a", "project-a", "session-a", 2, now).unwrap();
        session.revoke("request-a");
        assert_eq!(
            session.admit(grant(now), now),
            Err(MemorySessionDenial::Closed)
        );
    }

    #[test]
    fn session_capacity_never_evicts_consumed_grants() {
        let now = UNIX_EPOCH;
        let mut session =
            MemoryDisclosureSession::new("principal-a", "project-a", "session-a", 2, now).unwrap();
        for index in 0..MAX_SESSION_REQUESTS {
            let id = format!("request-{index}");
            let source = MemoryDisclosureSnapshot {
                grant_id: &id,
                binding: MemoryDisclosureBinding {
                    request_id: &id,
                    ..binding(&RECORDS)
                },
                ..grant(now)
            };
            session.admit(source, now).unwrap();
            session.revoke(&id);
        }
        assert_eq!(
            session.admit(grant(now), now),
            Err(MemorySessionDenial::Capacity)
        );
        let mut source = grant(now);
        source.grant_id = "request-0";
        source.binding.request_id = "request-0";
        assert_eq!(
            session.admit(source, now),
            Err(MemorySessionDenial::Duplicate)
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
        let no_membership = MemoryDisclosureBinding {
            membership_revision: 0,
            ..binding(&RECORDS)
        };
        assert_eq!(
            assess_memory_disclosure(Some(&grant), &no_membership, 2, now),
            MemoryDisclosureAssessment::Denied(MemoryDisclosureDenial::BindingInvalid)
        );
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
