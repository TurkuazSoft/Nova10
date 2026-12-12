// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/main.rs
// Amac: Kanonik CLI ve mevcut Python config servislerine baglanti
// Modul - Rust
// Version: 0.1.0
// Aciklama: Salt okunur config kontrolu; production worker launch yok
// Bagimli Oldugu Katman: Core

use std::{
    env,
    ffi::OsString,
    path::Path,
    process::{Command, ExitCode},
};

const HELP: &str = "NOVA10\nUsage: nova10 [--help | --version | check-config --app-root PATH --python PATH]";

fn invalid_arguments() -> ExitCode {
    eprintln!("{HELP}");
    ExitCode::from(2)
}

fn check_config(root: &Path, python: &Path) -> ExitCode {
    if !root.is_absolute() || !python.is_absolute() || !python.is_file() {
        eprintln!("NOVA10_CONFIG_PATH_INVALID");
        return ExitCode::from(2);
    }
    let Ok(root) = root.canonicalize() else {
        eprintln!("NOVA10_CONFIG_PATH_INVALID");
        return ExitCode::from(2);
    };
    let script = root.join("nova9.py");
    if !root.is_dir()
        || !script.is_file()
        || script.canonicalize().ok().as_ref() != Some(&script)
    {
        eprintln!("NOVA10_CONFIG_ENTRYPOINT_MISSING");
        return ExitCode::from(2);
    }

    // Both paths are explicitly selected by the local operator. No model
    // input, shell, PATH interpreter lookup or arbitrary Python arguments.
    match Command::new(python)
        .args(["-E", "-s", "-B"])
        .arg(script)
        .arg("--check-config")
        .current_dir(root)
        .status()
    {
        Ok(status) if status.success() => ExitCode::SUCCESS,
        Ok(_) => ExitCode::from(1),
        Err(_) => {
            eprintln!("NOVA10_CONFIG_CHECK_UNAVAILABLE");
            ExitCode::from(1)
        }
    }
}

fn main() -> ExitCode {
    let args: Vec<OsString> = env::args_os().skip(1).collect();
    match args.as_slice() {
        [] => {
            println!("{HELP}");
            ExitCode::SUCCESS
        }
        [arg] if arg == "--version" => {
            println!("NOVA10 {}", env!("CARGO_PKG_VERSION"));
            ExitCode::SUCCESS
        }
        [arg] if arg == "--help" => {
            println!("{HELP}");
            ExitCode::SUCCESS
        }
        [command, root_flag, root, python_flag, python]
            if command == "check-config"
                && root_flag == "--app-root"
                && python_flag == "--python" =>
        {
            check_config(Path::new(root), Path::new(python))
        }
        _ => invalid_arguments(),
    }
}
