// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/gui.rs
// Amac: Kanonik CLI icinden gomulu masaustu sunum katmanini baslatir
// Modul - Rust
// Version: 0.1.0
// Aciklama: Explicit trusted Python; no alternate executable or inference path
// Bagimli Oldugu Katman: CLI | Presentation

use std::{
    env,
    path::Path,
    process::{Command, Stdio},
};

const GUI: &str = include_str!("gui.py");

#[derive(Debug, PartialEq, Eq)]
pub enum GuiError {
    UnsupportedPlatform,
    InvalidPython,
    UnsupportedPythonVersion,
    TkUnavailable,
    InvalidPreferences,
    CurrentExecutable,
    Launch,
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
    let binary = env::current_exe().map_err(|_| GuiError::CurrentExecutable)?;
    let mode = if smoke { "smoke" } else { "normal" };
    let mut command = Command::new(python);
    command
        .env_clear()
        .args(["-I", "-S", "-c", GUI])
        .arg(binary)
        .args([env!("CARGO_PKG_VERSION"), mode])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    if let Some(path) = preferences {
        command.arg(path);
    }
    if let Some(root) = env::var_os("SystemRoot") {
        command.env("SystemRoot", root);
    }
    let status = command.status().map_err(|_| GuiError::Launch)?;
    match status.code() {
        Some(0) => Ok(()),
        Some(3) => Err(GuiError::UnsupportedPythonVersion),
        Some(4) => Err(GuiError::TkUnavailable),
        _ => Err(GuiError::ChildFailure),
    }
}
