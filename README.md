<!--
Dosya Yolu: REPO_ROOT/README.md
Amac: Proje girisi
Modul - Markdown
Version: 0.1.0
Aciklama: Proje girisi
Bagimli Oldugu Katman: Documentation
-->
# NOVA10

Nova9 tabanli Nova10 urun revizyonu: mevcut Python uygulama kaynaklari ve Rust Foundation birlikte korunur. Rust yalniz somut ihtiyac oldugunda kullanilir. Bu dal taslaktir; calisan veya kurulabilir Nova10 surumu henuz dogrulanmamistir.

[Kaynak aktarimi, kapsam ve Rust donusum plani](docs/nova9-revision.md)

Asagidaki komutlar mevcut Rust Foundation'i ifade eder; aktarilan Python giris dosyalari henuz kanonik Nova10 akisi ile birlestirilmemistir.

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

CLI currently exposes version and help only. No worker execution or security enforcement is available yet.

[Architecture](docs/architecture.md) | [Foundation acceptance](docs/foundation.md)
