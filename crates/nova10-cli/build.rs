// Dosya Yolu: REPO_ROOT/crates/nova10-cli/build.rs
// Amac: Windows EXE'de kanonik uygulama simgesini kaynak olarak gom.
// Modul - Rust build script
// Bagimli Oldugu Katman: Windows SDK | Branding

use std::{env, fs, path::PathBuf, process::Command};

fn sdk_rc() -> PathBuf {
    let default = PathBuf::from("rc.exe");
    if let Some(path) = env::var_os("PATH") {
        for dir in env::split_paths(&path) {
            let candidate = dir.join("rc.exe");
            if candidate.is_file() {
                return candidate;
            }
        }
    }
    let mut candidates = Vec::new();
    if let Some(program_files) = env::var_os("ProgramFiles(x86)") {
        let root = PathBuf::from(program_files)
            .join("Windows Kits")
            .join("10")
            .join("bin");
        if let Ok(entries) = fs::read_dir(root) {
            for entry in entries.flatten() {
                let name = entry.file_name();
                let name = name.to_string_lossy();
                let parts: Option<Vec<u32>> = name.split('.').map(|x| x.parse().ok()).collect();
                if let Some(version) = parts {
                    let rc = entry.path().join("x64").join("rc.exe");
                    if version.len() == 4 && rc.is_file() {
                        candidates.push((version, rc));
                    }
                }
            }
        }
    }
    candidates.sort_unstable_by(|(a, _), (b, _)| a.cmp(b));
    candidates.pop().map(|(_, path)| path).unwrap_or(default)
}

fn main() {
    println!("cargo:rerun-if-changed=../../assets/branding/nova10.ico");
    println!("cargo:rerun-if-changed=nova10.rc");
    if env::var("CARGO_CFG_TARGET_OS").as_deref() != Ok("windows") {
        return;
    }
    if env::var("CARGO_CFG_TARGET_ENV").as_deref() != Ok("msvc") {
        panic!("NOVA10_ICON_REQUIRES_WINDOWS_MSVC_SDK");
    }
    let root = PathBuf::from(env::var_os("CARGO_MANIFEST_DIR").expect("manifest dir"));
    let out = PathBuf::from(env::var_os("OUT_DIR").expect("out dir")).join("nova10-branding.res");
    let source = root.join("nova10.rc");
    let icon = root.join("../../assets/branding/nova10.ico");
    assert!(icon.is_file(), "NOVA10_ICON_MISSING");
    let status = Command::new(sdk_rc())
        .current_dir(&root)
        .arg("/nologo")
        .arg("/fo")
        .arg(&out)
        .arg(source)
        .status()
        .expect("NOVA10_WINDOWS_RESOURCE_COMPILER_REQUIRED");
    assert!(
        status.success() && out.is_file(),
        "NOVA10_ICON_RESOURCE_FAILED"
    );
    println!("cargo:rustc-link-arg-bin=nova10={}", out.display());
}
