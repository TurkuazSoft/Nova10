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

Run the complete platform verification locally (PowerShell 7, trusted Python
3.10+, Rust toolchain from rust-toolchain.toml; Linux also requires setpriv
and the installed system libseccomp.so.2 for a test-only syscall probe):

```powershell
pwsh -NoProfile -File ./scripts/verify-foundation.ps1
```

Pass `-PythonPath` with a trusted absolute executable path if needed.
This runs the base platform checks, including required native and Python
fixtures. Hosted Windows CI additionally selects suspended AppContainer
identity qualification. Dependency review remains a separate CI job. No production
worker is launched; test fixtures only.

On a Linux host already authorized to drop its capability bounding set, run
strict native bounding-set qualification with the same script:

```powershell
pwsh -NoProfile -File ./scripts/verify-foundation.ps1 -RequireLinuxBoundingSet
```

For a Linux host that permits user, mount and network namespaces and has trusted
util-linux unshare, mount and setpriv, select the combined strict namespace
and capability-drop fixture too:

```powershell
pwsh -NoProfile -File ./scripts/verify-foundation.ps1 -RequireLinuxBoundingSet -RequireLinuxNamespaces
```

On Windows, the locally opt-in (required in hosted Windows CI) suspended
AppContainer qualification runs a suspended identity/termination case and a
separate fixed system help-execution case, each with a temporary test profile.
The suspended case also checks synthetic file access under its verified token;
a third case stages a fixed Rust test executable to check live file access
and a fixed IPv4 loopback observation (no external network or firewall changes).
A timeout is reported as NOT QUALIFIED for explicit network policy denial:

```powershell
pwsh -NoProfile -File ./scripts/verify-foundation.ps1 -RequireWindowsAppContainer
```

No privilege elevation is attempted. The default foundation run explicitly
reports unselected strict qualifications as NOT RUN. These fixtures do not
grant full sandbox admission.

On the v0.2 alpha draft branch, try the single-line offline CLI fixture:

```sh
cargo run --locked -p nova10-cli -- chat --provider fixture
```

Enter one UTF-8 line (maximum 4096 bytes). The fixture reports the byte count,
not a model-generated response. It never calls a model, runs a tool, or grants
execution authority.

For an explicitly selected local Ollama model, start a trusted local-only
Ollama server separately and install the desired model yourself. No automatic
pull, provider fallback or tool dispatch occurs. For example, PowerShell:

```powershell
$python = (Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
cargo run --locked -p nova10-cli -- chat --provider ollama --model qwen2.5:3b --python "$python"
```

Choose a model tag already installed on your machine. The adapter uses only
127.0.0.1:11434/api/chat; the local server must itself be configured not to
forward requests to cloud services. A loopback endpoint is not proof of offline
inference or server authenticity. Use a trusted Python 3.10+ executable.
Prompt limit 4096 UTF-8 bytes, reply limit 16384 bytes, 120-second host deadline.
No saved conversation, tools, shell or task execution. Actual model inference
and portable artifact acceptance have not been verified. CI tests use a
synthetic loopback HTTP server. See https://docs.ollama.com/api/chat.

[Alpha roadmap and acceptance](docs/alpha-v0.2.md). No production worker
execution or security enforcement is available yet.

[Architecture](docs/architecture.md) | [Foundation acceptance](docs/foundation.md)
