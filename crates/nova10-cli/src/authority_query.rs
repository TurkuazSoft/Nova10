// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/authority_query.rs
// Amac: Salt okunur SQLite scope snapshot'ini native policy ile degerlendirmek
// Modul - Rust
// Version: 0.1.5
// Aciklama: Local operator diagnostics; no execution or authentication grant
// Bagimli Oldugu Katman: CLI | Runtime

use nova10_core::{RequestId, MAX_FRAME_BYTES};
use nova10_runtime::authority::{
    assess_scope, observe_assignment, observe_primary_claim, ActionScope, AssignmentSnapshot,
    EnvelopeSnapshot, EnvelopeStatus, ScopeAssessment,
};
use nova10_runtime::pipe_observer::{collect_output, OutputPipe};
use std::{
    collections::BTreeSet,
    path::Path,
    process::{Command, ExitCode, Stdio},
    time::{Duration, SystemTime, UNIX_EPOCH},
};

const MAGIC: &[u8] = b"N10AS5";
const MAX_SCOPE_ITEMS: u32 = 64;
const SNAPSHOT_TIMEOUT: Duration = Duration::from_secs(10);

struct Decoder<'a> {
    remaining: &'a [u8],
}

impl<'a> Decoder<'a> {
    fn take(&mut self, size: usize) -> Option<&'a [u8]> {
        if size > self.remaining.len() {
            return None;
        }
        let (value, rest) = self.remaining.split_at(size);
        self.remaining = rest;
        Some(value)
    }

    fn number(&mut self) -> Option<u32> {
        Some(u32::from_be_bytes(self.take(4)?.try_into().ok()?))
    }

    fn wide_number(&mut self) -> Option<u64> {
        Some(u64::from_be_bytes(self.take(8)?.try_into().ok()?))
    }

    fn flag(&mut self) -> Option<bool> {
        match self.number()? {
            0 => Some(false),
            1 => Some(true),
            _ => None,
        }
    }

    fn text(&mut self) -> Option<&'a str> {
        let size = usize::try_from(self.number()?).ok()?;
        std::str::from_utf8(self.take(size)?).ok()
    }

    fn time(&mut self) -> Option<SystemTime> {
        let micros = u64::from_be_bytes(self.take(8)?.try_into().ok()?);
        UNIX_EPOCH.checked_add(Duration::from_micros(micros))
    }

    fn scope(&mut self) -> Option<BTreeSet<String>> {
        let count = self.number()?;
        if count > MAX_SCOPE_ITEMS {
            return None;
        }
        let mut values = BTreeSet::new();
        for _ in 0..count {
            let value = self.text()?;
            if value.is_empty() || !values.insert(value.to_owned()) {
                return None;
            }
        }
        Some(values)
    }
}

fn assess(data: &[u8], expected: &RequestId, now: SystemTime) -> Option<String> {
    if data.len() > MAX_FRAME_BYTES {
        return None;
    }
    let mut decoder = Decoder {
        remaining: data.strip_prefix(MAGIC)?,
    };
    if RequestId::parse(decoder.text()?).ok()?.as_str() != expected.as_str() {
        return None;
    }
    let goal_id = RequestId::parse(decoder.text()?).ok()?;
    let envelope_id = RequestId::parse(decoder.text()?).ok()?;
    let status = match decoder.text()? {
        "ACTIVE" => EnvelopeStatus::Active,
        "EXPIRED" => EnvelopeStatus::Expired,
        "REVOKED" => EnvelopeStatus::Revoked,
        "SUPERSEDED" => EnvelopeStatus::Superseded,
        _ => return None,
    };
    let capability = decoder.text()?;
    let resource = decoder.text()?;
    let risk_level = decoder.number()?;
    let risk_ceiling = decoder.number()?;
    let active_count = decoder.number()?;
    let issued_at = decoder.time()?;
    let expires_at = decoder.time()?;
    let capabilities = decoder.scope()?;
    let resources = decoder.scope()?;
    let action_revision = decoder.wide_number()?;
    let goal_revision = decoder.wide_number()?;
    let action_state = decoder.text()?;
    let owner_present = decoder.flag()?;
    let owner_valid = decoder.flag()?;
    let lease_expiry = if decoder.flag()? {
        Some(decoder.time()?)
    } else {
        None
    };
    let goal_state = decoder.text()?;
    let assignment_count = decoder.number()?;
    let assignment = match assignment_count {
        0 | 2 => None,
        1 => Some(AssignmentSnapshot {
            envelope_id: decoder.text()?,
            state: decoder.text()?,
            expires_at: decoder.time()?,
            worker_state: decoder.text()?,
            desired_state: decoder.text()?,
            worker_identity_present: decoder.flag()?,
            claim_owner_matches: decoder.flag()?,
            resource_links_match: decoder.flag()?,
            resource_required: decoder.flag()?,
            scheduler_links_match: decoder.flag()?,
            resource_expires_at: if decoder.flag()? {
                Some(decoder.time()?)
            } else {
                None
            },
        }),
        _ => return None,
    };
    // Storage projects only a fixed plan observation, never plan payload or authority.
    let plan_observation = match decoder.text()? {
        "MISSING" => "MISSING",
        "AMBIGUOUS" => "AMBIGUOUS",
        "ENVELOPE_MISMATCH" => "ENVELOPE_MISMATCH",
        "STEP_MISSING" => "STEP_MISSING",
        "STEP_MISMATCH" => "STEP_MISMATCH",
        "MATCHED" => "MATCHED",
        _ => return None,
    };
    // A matching durable native record is not an authenticated native session.
    let native_session_observation = match decoder.text()? {
        "UNASSIGNED" if assignment_count != 1 => "UNASSIGNED",
        "MISSING_WORKER" if assignment_count == 1 => "MISSING_WORKER",
        "ABSENT" if assignment_count == 1 => "ABSENT",
        "INACTIVE" if assignment_count == 1 => "INACTIVE",
        "MISMATCH" if assignment_count == 1 => "MISMATCH",
        "RECORDED" if assignment_count == 1 => "RECORDED",
        _ => return None,
    };
    if action_revision == 0
        || goal_revision == 0
        || (owner_valid && !owner_present)
        || !decoder.remaining.is_empty()
    {
        return None;
    }

    let envelope = EnvelopeSnapshot {
        envelope_id: &envelope_id,
        goal_id: &goal_id,
        status,
        issued_at,
        expires_at,
        capabilities: &capabilities,
        resources: &resources,
        risk_ceiling,
    };
    let action = ActionScope {
        envelope_id: &envelope_id,
        goal_id: &goal_id,
        capability,
        resource,
        risk_level,
    };
    let result = match assess_scope(&envelope, &action, now) {
        ScopeAssessment::Eligible if active_count == 1 => "ELIGIBLE".to_owned(),
        ScopeAssessment::Eligible => "DENIED:ACTIVE_ENVELOPE_COUNT".to_owned(),
        ScopeAssessment::Denied(reason) => format!("DENIED:{reason:?}"),
    };
    let claim = observe_primary_claim(action_state, owner_present, owner_valid, lease_expiry, now);
    let assignment_observation = observe_assignment(
        goal_state,
        &envelope_id,
        action_state,
        assignment_count,
        assignment.as_ref(),
        now,
    );
    Some(format!(
        "{{\"scope_assessment\":\"{result}\",\"claim_observation\":\"{claim:?}\",\"assignment_observation\":\"{assignment_observation:?}\",\"plan_observation\":\"{plan_observation}\",\"native_session_observation\":\"{native_session_observation}\",\"action_revision\":{action_revision},\"goal_revision\":{goal_revision},\"execution_enabled\":false}}"
    ))
}

// The trusted local operator selects the same app root and interpreter as
// the existing CLI. The Python child projects records, not a policy result.
// This diagnostic never issues a capability or authorizes a side effect.
pub(crate) fn run(root: &Path, python: &Path, identifier: &str) -> ExitCode {
    let Ok(expected) = RequestId::parse(identifier) else {
        return ExitCode::from(2);
    };
    if !root.is_absolute() || !python.is_absolute() || !python.is_file() {
        return ExitCode::from(2);
    }
    let Ok(root) = root.canonicalize() else {
        return ExitCode::from(2);
    };
    let script = root.join("nova9ctl.py");
    if !script.is_file() || script.canonicalize().ok().as_ref() != Some(&script) {
        return ExitCode::from(2);
    }

    let Ok(child) = Command::new(python)
        .args(["-E", "-s", "-B"])
        .arg(script)
        .args(["--export-authority-snapshot", identifier])
        .current_dir(root)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
    else {
        eprintln!("NOVA10_AUTHORITY_SNAPSHOT_UNAVAILABLE");
        return ExitCode::from(1);
    };
    let data = match collect_output(child, OutputPipe::Stdout, SNAPSHOT_TIMEOUT) {
        Ok(data) => data,
        Err(failure) => {
            // Typed diagnostic only; never expose child stdout or secret values.
            eprintln!("NOVA10_AUTHORITY_SNAPSHOT_UNAVAILABLE: {failure:?}");
            return ExitCode::from(1);
        }
    };
    let Some(result) = assess(&data, &expected, SystemTime::now()) else {
        eprintln!("NOVA10_AUTHORITY_SNAPSHOT_INVALID");
        return ExitCode::from(1);
    };
    // All result strings originate in native policy, never in child text.
    println!("{result}");
    ExitCode::SUCCESS
}
