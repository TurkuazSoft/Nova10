// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/goal_store.rs
// Amac: Native runtime icin sinirli SQLite storage bridge
// Modul - Rust
// Version: 0.1.0
// Aciklama: Explicit trusted Python; draft-only storage, no execution authority
// Bagimli Oldugu Katman: Runtime | Repository

use crate::goal::{valid_draft_id, valid_title, GoalState, MAX_GOAL_LIST, MAX_TITLE_BYTES};
use std::{
    io::{Read, Write},
    path::Path,
    process::{Command, Stdio},
    sync::mpsc,
    thread,
    time::{Duration, Instant},
};

const ADAPTER: &str = include_str!("goal_store.py");
const HEADER: &str = "NOVA10-GOALS/1\n";
const MAX_OUTPUT: usize = 16_384;
const DEADLINE: Duration = Duration::from_secs(15);

#[derive(Debug, PartialEq, Eq)]
pub enum StoreError {
    InvalidConfiguration,
    InvalidTitle,
    Communication,
    Deadline,
    Storage,
    InvalidResponse,
    Cleanup,
}

#[derive(Debug, PartialEq, Eq)]
pub struct GoalDraft {
    pub id: String,
    pub title: String,
}

#[derive(Clone, Copy)]
pub enum Operation<'a> {
    Init,
    Create(&'a str),
    List,
}

fn parse_rows(text: &str) -> Result<Vec<GoalDraft>, StoreError> {
    let body = text
        .strip_prefix(HEADER)
        .ok_or(StoreError::InvalidResponse)?;
    let mut drafts: Vec<GoalDraft> = Vec::new();
    if body.is_empty() {
        return Ok(drafts);
    }
    let body = body.strip_suffix('\n').ok_or(StoreError::InvalidResponse)?;
    for line in body.split('\n') {
        let mut fields = line.split('\t');
        let id = fields.next().ok_or(StoreError::InvalidResponse)?;
        let state = fields.next().ok_or(StoreError::InvalidResponse)?;
        let revision = fields.next().ok_or(StoreError::InvalidResponse)?;
        let title = fields.next().ok_or(StoreError::InvalidResponse)?;
        if !valid_draft_id(id)
            || GoalState::parse(state) != Some(GoalState::Created)
            || revision != "1"
            || !valid_title(title)
            || fields.next().is_some()
            || drafts.len() >= MAX_GOAL_LIST
            || drafts.iter().any(|draft| draft.id == id)
        {
            return Err(StoreError::InvalidResponse);
        }
        drafts.push(GoalDraft {
            id: id.to_owned(),
            title: title.to_owned(),
        });
    }
    Ok(drafts)
}

// @dev-id NOVA10-GOAL-004
// @purpose Only host-selected operations and bounded data reach the storage adapter.
// @reason Draft persistence must not bypass native admission or grant READY.
// @contract Trusted interpreter and directory; no arbitrary SQL or process dispatch.
pub fn operate(
    python: &Path,
    directory: &Path,
    operation: Operation<'_>,
) -> Result<Vec<GoalDraft>, StoreError> {
    if !python.is_absolute() || !python.is_file() || !directory.is_absolute() {
        return Err(StoreError::InvalidConfiguration);
    }
    let (verb, title) = match operation {
        Operation::Init => ("init", ""),
        Operation::List => ("list", ""),
        Operation::Create(title) if valid_title(title) => ("create", title),
        Operation::Create(_) => return Err(StoreError::InvalidTitle),
    };
    let mut command = Command::new(python);
    command
        .env_clear()
        .args(["-I", "-S", "-c", ADAPTER, verb])
        .arg(directory)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    #[cfg(windows)]
    if let Some(root) = std::env::var_os("SystemRoot") {
        command.env("SystemRoot", root);
    }
    let mut child = command.spawn().map_err(|_| StoreError::Communication)?;
    let started = Instant::now();
    let result = (|| {
        let mut input = child.stdin.take().ok_or(StoreError::Communication)?;
        let output = child.stdout.take().ok_or(StoreError::Communication)?;
        let payload = title.as_bytes().to_vec();
        let (send, receive) = mpsc::sync_channel(1);
        let worker = thread::Builder::new()
            .spawn(move || {
                let result = (|| {
                    input.write_all(&payload)?;
                    drop(input);
                    let mut bytes = Vec::new();
                    output
                        .take((MAX_OUTPUT + 1) as u64)
                        .read_to_end(&mut bytes)?;
                    Ok::<_, std::io::Error>(bytes)
                })();
                let _ = send.send(result);
            })
            .map_err(|_| StoreError::Communication)?;
        let bytes = receive
            .recv_timeout(DEADLINE.saturating_sub(started.elapsed()))
            .map_err(|error| match error {
                mpsc::RecvTimeoutError::Timeout => StoreError::Deadline,
                mpsc::RecvTimeoutError::Disconnected => StoreError::Communication,
            })?
            .map_err(|_| StoreError::Communication)?;
        worker.join().map_err(|_| StoreError::Communication)?;
        loop {
            if started.elapsed() >= DEADLINE {
                return Err(StoreError::Deadline);
            }
            if let Some(status) = child.try_wait().map_err(|_| StoreError::Communication)? {
                if !status.success() {
                    return Err(StoreError::Storage);
                }
                break;
            }
            thread::sleep(Duration::from_millis(10));
        }
        if bytes.len() > MAX_OUTPUT {
            return Err(StoreError::InvalidResponse);
        }
        let text = String::from_utf8(bytes).map_err(|_| StoreError::InvalidResponse)?;
        let drafts = parse_rows(&text)?;
        match operation {
            Operation::Init if drafts.is_empty() => Ok(drafts),
            Operation::List => Ok(drafts),
            Operation::Create(title) if drafts.len() == 1 && drafts[0].title == title => Ok(drafts),
            _ => Err(StoreError::InvalidResponse),
        }
    })();
    if result.is_err() && child.try_wait().map_err(|_| StoreError::Cleanup)?.is_none() {
        if child.kill().is_err() && child.try_wait().map_err(|_| StoreError::Cleanup)?.is_none() {
            return Err(StoreError::Cleanup);
        }
        let cleanup_started = Instant::now();
        while child.try_wait().map_err(|_| StoreError::Cleanup)?.is_none() {
            if cleanup_started.elapsed() >= Duration::from_secs(5) {
                return Err(StoreError::Cleanup);
            }
            thread::sleep(Duration::from_millis(10));
        }
    }
    result
}

pub fn read_title(reader: impl Read) -> Result<String, StoreError> {
    let mut bytes = Vec::new();
    reader
        .take((MAX_TITLE_BYTES + 3) as u64)
        .read_to_end(&mut bytes)
        .map_err(|_| StoreError::Communication)?;
    if bytes.last() == Some(&b'\n') {
        bytes.pop();
        if bytes.last() == Some(&b'\r') {
            bytes.pop();
        }
    }
    let title = String::from_utf8(bytes).map_err(|_| StoreError::InvalidTitle)?;
    if !valid_title(&title) {
        return Err(StoreError::InvalidTitle);
    }
    Ok(title)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn response_never_accepts_execution_state() {
        let id = "0123456789abcdef0123456789abcdef";
        assert!(parse_rows(HEADER).unwrap().is_empty());
        let valid = format!("{HEADER}{id}\tCREATED\t1\tExample\n");
        assert_eq!(parse_rows(&valid).unwrap()[0].title, "Example");
        for bad in [
            format!("{HEADER}{id}\tREADY\t1\tExample\n"),
            format!("{HEADER}{id}\tCREATED\t2\tExample\n"),
            format!("{valid}{id}\tCREATED\t1\tDuplicate\n"),
            format!("{HEADER}{id}\tCREATED\t1\tExample"),
        ] {
            assert_eq!(parse_rows(&bad), Err(StoreError::InvalidResponse));
        }
    }

    #[test]
    fn title_reads_only_one_bounded_line() {
        assert_eq!(read_title(&b"Goal\r\n"[..]).unwrap(), "Goal");
        assert_eq!(read_title(&b"a\nb"[..]), Err(StoreError::InvalidTitle));
        assert_eq!(
            read_title(&vec![b'x'; MAX_TITLE_BYTES + 1][..]),
            Err(StoreError::InvalidTitle)
        );
    }
}
