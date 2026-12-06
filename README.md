<!--
Dosya Yolu: REPO_ROOT/README.md
Amac: Proje girisi
Modul - Markdown
Version: 0.1.0
Aciklama: Proje girisi
Bagimli Oldugu Katman: Documentation
-->
# NOVA10

Native AI runtime: Rust core, Python intelligence plane. Experimental, unreleased foundation draft.

From repository root with Rust 1.85.1:

```sh
cargo run --locked -p nova10-cli -- --version
cargo run --locked -p nova10-cli -- --help
cargo test --workspace --locked
```

CLI currently exposes version and help only. No worker execution or security enforcement is available yet.

[Architecture](docs/architecture.md) | [Foundation acceptance](docs/foundation.md)
