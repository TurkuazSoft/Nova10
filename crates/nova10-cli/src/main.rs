// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/main.rs
// Amac: Salt okunur kanonik CLI
// Modul - Rust
// Version: 0.1.0
// Aciklama: Salt okunur kanonik CLI
// Bagimli Oldugu Katman: Core

use std::{env, process::ExitCode};

const HELP: &str = "NOVA10\nUsage: nova10 [--help | --version]";

fn main() -> ExitCode {
    let mut args = env::args_os().skip(1);
    let arg = args.next();
    if args.next().is_some() {
        eprintln!("{HELP}");
        return ExitCode::from(2);
    }
    match arg.as_deref().and_then(|s| s.to_str()) {
        Some("--version") => {
            println!("NOVA10 {}", env!("CARGO_PKG_VERSION"));
            ExitCode::SUCCESS
        }
        Some("--help") => {
            println!("{HELP}");
            ExitCode::SUCCESS
        }
        None if arg.is_none() => {
            println!("{HELP}");
            ExitCode::SUCCESS
        }
        _ => {
            eprintln!("{HELP}");
            ExitCode::from(2)
        }
    }
}
