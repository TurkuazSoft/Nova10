// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/goal.rs
// Amac: Native goal lifecycle ve yetkisiz taslak kontrati
// Modul - Rust
// Version: 0.1.0
// Aciklama: Domain policy only; state legality is not execution authority
// Bagimli Oldugu Katman: Runtime | Core

pub const MAX_TITLE_BYTES: usize = 512;
pub const MAX_GOAL_LIST: usize = 20;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum GoalState {
    Created,
    Ready,
    Running,
    Waiting,
    Paused,
    Recovering,
    BlockedAuthority,
    Completed,
    Failed,
    Cancelled,
}

impl GoalState {
    pub const ALL: [Self; 10] = [
        Self::Created,
        Self::Ready,
        Self::Running,
        Self::Waiting,
        Self::Paused,
        Self::Recovering,
        Self::BlockedAuthority,
        Self::Completed,
        Self::Failed,
        Self::Cancelled,
    ];

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Created => "CREATED",
            Self::Ready => "READY",
            Self::Running => "RUNNING",
            Self::Waiting => "WAITING",
            Self::Paused => "PAUSED",
            Self::Recovering => "RECOVERING",
            Self::BlockedAuthority => "BLOCKED_AUTHORITY",
            Self::Completed => "COMPLETED",
            Self::Failed => "FAILED",
            Self::Cancelled => "CANCELLED",
        }
    }

    pub fn parse(value: &str) -> Option<Self> {
        Self::ALL
            .into_iter()
            .find(|state| state.as_str() == value)
    }

    pub const fn terminal(self) -> bool {
        matches!(self, Self::Completed | Self::Failed | Self::Cancelled)
    }

    // @dev-id NOVA10-GOAL-001
    // @purpose Preserve lifecycle edges without granting execution rights.
    // @reason Transition shape, authority and execution evidence are distinct.
    // @contract No mutation or admission; callers must enforce all other gates.
    pub const fn permits(self, target: Self) -> bool {
        use GoalState::*;
        match self {
            Created => matches!(target, Ready | Cancelled),
            Ready => matches!(target, Running | Paused | Cancelled),
            Running => matches!(
                target,
                Waiting | Paused | Recovering | BlockedAuthority | Completed | Failed | Cancelled
            ),
            Waiting => matches!(target, Ready | Running | Paused | Cancelled),
            Paused | BlockedAuthority => matches!(target, Ready | Cancelled),
            Recovering => matches!(
                target,
                Running | Waiting | BlockedAuthority | Failed | Cancelled
            ),
            Completed | Failed | Cancelled => false,
        }
    }
}

// @dev-id NOVA10-GOAL-002
// @purpose Bounded inert operator title; no commands or authority fields.
pub fn valid_title(title: &str) -> bool {
    !title.trim().is_empty()
        && title.len() <= MAX_TITLE_BYTES
        && !title.chars().any(char::is_control)
}

pub fn valid_draft_id(value: &str) -> bool {
    value.len() == 32
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lifecycle_contract_and_terminal_states() {
        use GoalState::*;
        let expected: [&[GoalState]; 10] = [
            &[Ready, Cancelled],
            &[Running, Paused, Cancelled],
            &[
                Waiting,
                Paused,
                Recovering,
                BlockedAuthority,
                Completed,
                Failed,
                Cancelled,
            ],
            &[Ready, Running, Paused, Cancelled],
            &[Ready, Cancelled],
            &[Running, Waiting, BlockedAuthority, Failed, Cancelled],
            &[Ready, Cancelled],
            &[],
            &[],
            &[],
        ];
        for (state, targets) in GoalState::ALL.into_iter().zip(expected) {
            assert_eq!(GoalState::parse(state.as_str()), Some(state));
            assert_eq!(state.terminal(), targets.is_empty());
            for target in GoalState::ALL {
                assert_eq!(state.permits(target), targets.contains(&target));
            }
        }
        assert_eq!(GoalState::parse("RUN"), None);
    }

    #[test]
    fn draft_inputs_are_bounded_and_inert() {
        assert!(valid_title("Turkce gorev"));
        assert!(valid_title(&"a".repeat(MAX_TITLE_BYTES)));
        assert!(!valid_title(&"a".repeat(MAX_TITLE_BYTES + 1)));
        for value in ["", "  ", "a\nb", "a\tb", "a\u{007f}b"] {
            assert!(!valid_title(value));
        }
        assert!(valid_draft_id("0123456789abcdef0123456789abcdef"));
        assert!(!valid_draft_id("0123456789ABCDEF0123456789ABCDEF"));
    }
}
