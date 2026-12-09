// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/gui.rs
// Amac: Kanonik CLI icinden gomulu masaustu sunum katmanini baslatir
// Modul - Rust
// Version: 0.1.0
// Aciklama: Explicit trusted Python; no alternate executable or inference path
// Bagimli Oldugu Katman: CLI | Presentation

use std::{
    env,
    io::Write,
    path::Path,
    process::{Command, Stdio},
};

const GUI: &str = include_str!("gui.py");
const MAX_GUI_BYTES: usize = 256 * 1024;
const BOOTSTRAP: &str = concat!(
    "import sys; ",
    "exec(compile(sys.stdin.buffer.read(262145), '<nova10-gui>', 'exec'))"
);

#[derive(Debug, PartialEq, Eq)]
pub enum GuiError {
    UnsupportedPlatform,
    InvalidPython,
    UnsupportedPythonVersion,
    TkUnavailable,
    InvalidPreferences,
    CurrentExecutable,
    Launch,
    SourceDelivery,
    ChildFailure,
}

// @dev-id NOVA10-GUI-002
// @purpose Explicit interpreter ile sabit gomulu Tk sunumunu baslatir.
// @reason Tek kanonik executable ve kullanici secimli guvenilir runtime korunur.
// @contract Windows alpha only; no automatic interpreter discovery or shell.
pub fn launch(python: &Path, smoke: bool, preferences: Option<&Path>) -> Result<(), GuiError> {
    if !cfg!(windows) {
        return Err(GuiError::UnsupportedPlatform);
    }
    if !python.is_absolute() || !python.is_file() {
        return Err(GuiError::InvalidPython);
    }
    if preferences.is_some_and(|path| smoke || !path.is_absolute()) {
        return Err(GuiError::InvalidPreferences);
    }
    if GUI.len() > MAX_GUI_BYTES {
        return Err(GuiError::SourceDelivery);
    }
    let binary = env::current_exe().map_err(|_| GuiError::CurrentExecutable)?;
    let mode = if smoke { "smoke" } else { "normal" };
    let mut command = Command::new(python);
    command
        .env_clear()
        .args(["-I", "-S", "-c", BOOTSTRAP])
        .arg(binary)
        .args([env!("CARGO_PKG_VERSION"), mode])
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    if let Some(path) = preferences {
        command.arg(path);
    }
    if let Some(root) = env::var_os("SystemRoot") {
        command.env("SystemRoot", root);
    }
    // @dev-id NOVA10-GUI-008
    // @purpose Transfer trusted embedded UTF-8 source outside command-line limits.
    // @contract Fixed bootstrap; no user/model code; close the pipe before wait.
    let mut child = command.spawn().map_err(|_| GuiError::Launch)?;
    let delivered = child
        .stdin
        .take()
        .is_some_and(|mut input| input.write_all(GUI.as_bytes()).is_ok());
    if !delivered {
        let _ = child.kill();
        let _ = child.wait();
        return Err(GuiError::SourceDelivery);
    }
    let status = child.wait().map_err(|_| GuiError::ChildFailure)?;
    match status.code() {
        Some(0) => Ok(()),
        Some(3) => Err(GuiError::UnsupportedPythonVersion),
        Some(4) => Err(GuiError::TkUnavailable),
        _ => Err(GuiError::ChildFailure),
    }
}


#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn embedded_gui_fits_source_budget_not_command_line_budget() {
        assert!(GUI.len() <= MAX_GUI_BYTES);
        assert!(BOOTSTRAP.len() < 256);
        assert!(!BOOTSTRAP.contains(GUI));
    }
}
