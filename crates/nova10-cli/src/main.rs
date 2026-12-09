// Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/main.rs
// Amac: Salt okunur kanonik CLI ve deneysel sohbet girisi
// Modul - Rust
// Version: 0.1.0
// Aciklama: Explicit fixture or local Ollama provider
// Bagimli Oldugu Katman: Core | CLI

use std::{env, ffi::OsString, io, path::PathBuf, process::ExitCode};

mod chat;
mod gui;

const HELP: &str = concat!(
    "NOVA10\nUsage: nova10 [--help | --version]\n",
    "  nova10 goals init|create|list --directory ABSOLUTE_PATH --python ABSOLUTE_PATH\n",
    "  nova10 models --provider ollama --python ABSOLUTE_PATH\n",
    "  nova10 gui --python ABSOLUTE_PATH [--smoke | --preferences ABSOLUTE_PATH]\n",
    "  nova10 chat --provider fixture\n",
    "  nova10 chat --provider ollama --model NAME:TAG --python ABSOLUTE_PATH\n",
    "  nova10 chat --interactive --provider ollama --model NAME:TAG --python ABSOLUTE_PATH\n",
    "  nova10 chat --interactive --provider ollama --profile ABSOLUTE_PATH --python ABSOLUTE_PATH\n",
    "Chat reads one UTF-8 line by default. Interactive: /reset, /exit.\n",
    "  Machine interface: chat --interactive --framed --provider ...\n",
    "Fixture is not an AI model."
);

fn parse_provider(mut args: impl Iterator<Item = OsString>) -> Option<chat::Provider> {
    if args.next()?.to_str()? != "--provider" {
        return None;
    }
    match args.next()?.to_str()? {
        "fixture" if args.next().is_none() => Some(chat::Provider::Fixture),
        "ollama" => {
            let selection = args.next()?;
            let value = args.next()?;
            if args.next()?.to_str()? != "--python" {
                return None;
            }
            let python = PathBuf::from(args.next()?);
            if args.next().is_some() {
                return None;
            }
            let model = match selection.to_str()? {
                "--model" => value.into_string().ok()?,
                "--profile" => match chat::profile::load_model(&PathBuf::from(value)) {
                    Ok(model) => model,
                    Err(error) => {
                        eprintln!("Model profili okunamadı: {error:?}");
                        return None;
                    }
                },
                _ => return None,
            };
            Some(chat::Provider::Ollama { python, model })
        }
        _ => None,
    }
}

fn parse_inventory_args(mut args: impl Iterator<Item = OsString>) -> Option<PathBuf> {
    if args.next()?.to_str()? != "--provider"
        || args.next()?.to_str()? != "ollama"
        || args.next()?.to_str()? != "--python"
    {
        return None;
    }
    let python = PathBuf::from(args.next()?);
    args.next().is_none().then_some(python)
}

fn parse_gui_args(
    mut args: impl Iterator<Item = OsString>,
) -> Option<(PathBuf, bool, Option<PathBuf>)> {
    if args.next()?.to_str()? != "--python" {
        return None;
    }
    let python = PathBuf::from(args.next()?);
    let (smoke, preferences) = match args.next() {
        None => (false, None),
        Some(arg) if arg == "--smoke" => (true, None),
        Some(arg) if arg == "--preferences" => (false, Some(PathBuf::from(args.next()?))),
        _ => return None,
    };
    args.next()
        .is_none()
        .then_some((python, smoke, preferences))
}

fn goals(mut args: impl Iterator<Item = OsString>) -> ExitCode {
    use nova10_runtime::goal_store::{self, Operation};

    let result = (|| {
        let verb = args.next()?;
        if args.next()?.to_str()? != "--directory" {
            return None;
        }
        let directory = PathBuf::from(args.next()?);
        if args.next()?.to_str()? != "--python" {
            return None;
        }
        let python = PathBuf::from(args.next()?);
        if args.next().is_some() {
            return None;
        }
        let title;
        let operation = match verb.to_str()? {
            "init" => Operation::Init,
            "list" => Operation::List,
            "create" => {
                title = match goal_store::read_title(io::stdin().lock()) {
                    Ok(title) => title,
                    Err(error) => return Some(Err(error)),
                };
                Operation::Create(&title)
            }
            _ => return None,
        };
        Some(goal_store::operate(&python, &directory, operation))
    })();
    match result {
        Some(Ok(drafts)) => {
            println!("NOVA10-GOALS/1");
            for draft in drafts {
                println!("{}\tCREATED\t1\t{}", draft.id, draft.title);
            }
            ExitCode::SUCCESS
        }
        Some(Err(error)) => {
            eprintln!("Görev taslağı işlemi başarısız: {error:?}");
            ExitCode::from(2)
        }
        None => {
            eprintln!("{HELP}");
            ExitCode::from(2)
        }
    }
}

fn main() -> ExitCode {
    let mut args = env::args_os().skip(1);
    let arg = args.next();
    match arg.as_deref().and_then(|s| s.to_str()) {
        Some("--version") if args.next().is_none() => {
            println!("NOVA10 {}", env!("CARGO_PKG_VERSION"));
            ExitCode::SUCCESS
        }
        Some("--help") if args.next().is_none() => {
            println!("{HELP}");
            ExitCode::SUCCESS
        }
        None if arg.is_none() => {
            println!("{HELP}");
            ExitCode::SUCCESS
        }
        Some("gui") => {
            let Some((python, smoke, preferences)) = parse_gui_args(args) else {
                eprintln!("{HELP}");
                return ExitCode::from(2);
            };
            match gui::launch(&python, smoke, preferences.as_deref()) {
                Ok(()) => {
                    if smoke {
                        println!("[PASS] Windows Tk fixture window, reply and reset");
                    }
                    ExitCode::SUCCESS
                }
                Err(error) => {
                    let hint = match error {
                        gui::GuiError::InvalidPython => "Geçerli mutlak Python yolunu seçin.",
                        gui::GuiError::UnsupportedPythonVersion => "Python 3.10 veya üstü gerekir.",
                        gui::GuiError::TkUnavailable => {
                            "Tk kurulu ve masaüstü erişilebilir olmalı."
                        }
                        gui::GuiError::InvalidPreferences => "Mutlak görünüm dosyası yolu gerekir.",
                        gui::GuiError::UnsupportedPlatform => {
                            "Alpha arayüzü yalnızca Windows içindir."
                        }
                        _ => "Nova10 ve güvenilir Python kurulumunu kontrol edin.",
                    };
                    eprintln!("Masaüstü arayüzü başlatılamadı: {error:?}");
                    eprintln!("{hint}");
                    ExitCode::from(2)
                }
            }
        }
        Some("goals") => goals(args),
        Some("models") => {
            let Some(python) = parse_inventory_args(args) else {
                eprintln!("{HELP}");
                return ExitCode::from(2);
            };
            match chat::list_models(&python) {
                Ok(models) => {
                    println!("Ollama: bağlantı başarılı.");
                    if models.is_empty() {
                        println!("Desteklenen model etiketi bulunamadı.");
                    }
                    for model in models {
                        println!("{model}");
                    }
                    ExitCode::SUCCESS
                }
                Err(error) => {
                    eprintln!("Model listesi alınamadı: {error:?}");
                    ExitCode::from(2)
                }
            }
        }
        Some("chat") => {
            let mut args = args.peekable();
            let interactive = args.peek().is_some_and(|arg| arg == "--interactive");
            if interactive {
                args.next();
            }
            let framed = interactive && args.peek().is_some_and(|arg| arg == "--framed");
            if framed {
                args.next();
            }
            let Some(provider) = parse_provider(args) else {
                eprintln!("{HELP}");
                return ExitCode::from(2);
            };
            if framed {
                return match chat::framed::run(provider, io::stdin().lock(), io::stdout().lock()) {
                    Ok(()) => ExitCode::SUCCESS,
                    Err(_) => ExitCode::from(2),
                };
            }
            if interactive {
                eprintln!("Sohbet modu: /reset veya /exit. Geçmiş yalnızca bellekte.");
                return match chat::interactive(provider, io::stdin().lock(), io::stdout().lock()) {
                    Ok(()) => ExitCode::SUCCESS,
                    Err(error) => {
                        eprintln!("Chat rejected: {error:?}");
                        ExitCode::from(2)
                    }
                };
            }
            match &provider {
                chat::Provider::Fixture => {
                    eprintln!("Deneme modu: bir satır yazın. Gerçek model kullanılmıyor.");
                }
                chat::Provider::Ollama { .. } => {
                    eprintln!("Ollama: bir satır yazın. Yalnızca metin sohbeti.");
                }
            }
            match chat::respond(provider, io::stdin().lock()) {
                Ok(response) => {
                    println!("{response}");
                    ExitCode::SUCCESS
                }
                Err(error) => {
                    eprintln!("Chat rejected: {error:?}");
                    ExitCode::from(2)
                }
            }
        }
        _ => {
            eprintln!("{HELP}");
            ExitCode::from(2)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn gui_requires_explicit_python_and_optional_smoke() {
        let parse = |args: &[&str]| parse_gui_args(args.iter().map(OsString::from));
        assert_eq!(
            parse(&["--python", "path"]),
            Some((PathBuf::from("path"), false, None))
        );
        assert_eq!(
            parse(&["--python", "path", "--smoke"]),
            Some((PathBuf::from("path"), true, None))
        );
        assert_eq!(
            parse(&["--python", "path", "--preferences", "appearance.conf"]),
            Some((
                PathBuf::from("path"),
                false,
                Some(PathBuf::from("appearance.conf"))
            ))
        );
        for args in [
            &[][..],
            &["--python"][..],
            &["--python", "path", "--preferences"][..],
            &["--python", "path", "--preferences", "file", "--smoke"][..],
            &["--python", "path", "--unknown"][..],
            &["--python", "path", "--smoke", "extra"][..],
        ] {
            assert!(parse(args).is_none());
        }
    }

    #[test]
    fn inventory_requires_explicit_ollama_and_python_arguments() {
        let parse = |args: &[&str]| parse_inventory_args(args.iter().map(OsString::from));
        assert_eq!(
            parse(&["--provider", "ollama", "--python", "path"]),
            Some(PathBuf::from("path"))
        );
        for args in [
            &[][..],
            &["--provider", "fixture", "--python", "path"][..],
            &["--provider", "ollama", "--python"][..],
            &["--provider", "ollama", "--python", "path", "extra"][..],
        ] {
            assert!(parse(args).is_none());
        }
    }

    #[test]
    fn profile_selection_reads_model_from_explicit_file() {
        use std::{
            fs::{self, OpenOptions},
            io::Write,
            time::{SystemTime, UNIX_EPOCH},
        };

        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path = env::temp_dir().join(format!(
            "nova10-profile-{}-{stamp}.conf",
            std::process::id()
        ));
        let mut file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&path)
            .unwrap();
        file.write_all(b"NOVA10-PROFILE/1\nmodel=qwen2.5:3b\n")
            .unwrap();
        drop(file);
        let parsed = parse_provider(
            [
                OsString::from("--provider"),
                OsString::from("ollama"),
                OsString::from("--profile"),
                path.clone().into_os_string(),
                OsString::from("--python"),
                OsString::from("trusted-python"),
            ]
            .into_iter(),
        );
        fs::remove_file(path).unwrap();
        assert!(matches!(
            parsed,
            Some(chat::Provider::Ollama { python, model })
                if model == "qwen2.5:3b" && python == PathBuf::from("trusted-python")
        ));
    }

    #[test]
    fn provider_requires_explicit_exact_arguments() {
        let parse = |args: &[&str]| parse_provider(args.iter().map(OsString::from));
        assert!(matches!(
            parse(&["--provider", "fixture"]),
            Some(chat::Provider::Fixture)
        ));
        assert!(matches!(
            parse(&[
                "--provider",
                "ollama",
                "--model",
                "qwen2.5:3b",
                "--python",
                "path"
            ]),
            Some(chat::Provider::Ollama { .. })
        ));
        for args in [
            &[][..],
            &["--provider", "ollama"][..],
            &["--provider", "unknown"][..],
            &["--provider", "fixture", "extra"][..],
        ] {
            assert!(parse(args).is_none());
        }
    }
}
