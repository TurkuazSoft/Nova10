<!--
Dosya Yolu: REPO_ROOT/README.md
Amac: Proje girisi
Modul - Markdown
Version: 0.1.2
Aciklama: Proje girisi
Bagimli Oldugu Katman: Documentation
-->
# NOVA10

Nova9 tabanli Nova10 urun revizyonu: mevcut Python uygulama kaynaklari ve Rust Foundation birlikte korunur. Rust yalniz somut ihtiyac oldugunda kullanilir. Bu dal taslaktir; calisan veya kurulabilir Nova10 surumu henuz dogrulanmamistir.

[Kaynak aktarimi, kapsam ve Rust donusum plani](docs/nova9-revision.md)

Kanonik Rust CLI, mevcut Python config servislerine ve uygulamanin gozlem moduna baglanir. Otomatik gorev/worker execution henuz entegre degildir. Guvenilir yerel Python 3.12 ve requirements.txt bagimliliklari ile, mutlak uygulama ve Python executable yollarini operator secmelidir.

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

## Application configuration check

`nova10 check-config --app-root PATH --python PATH`

Both paths must be absolute. Use the Nova10 source/installation directory
and a trusted Python interpreter with the project's dependencies installed.
The command invokes the existing Python bootstrap entrypoint in read-only
config-check mode. It validates the bundled startup config and resolves
data targets without creating them or starting services. It does not test
runtime availability, port availability, external config, worker launch,
or security qualification. Full verification is deferred.

## Application lifecycle and queries (development draft)

```text
nova10 run --app-root PATH --python PATH
nova10 run --app-root PATH --python PATH --once
nova10 status --app-root PATH --python PATH
nova10 goals --app-root PATH --python PATH
nova10 resources --app-root PATH --python PATH
nova10 plugins --app-root PATH --python PATH
nova10 goal ID --app-root PATH --python PATH
nova10 goal-plan ID --app-root PATH --python PATH
nova10 plugin-capabilities ID --app-root PATH --python PATH
```

Use trusted absolute paths as with check-config. Run the query command in
another terminal while the application is running. The existing Python
composition initializes Nova10-specific SQLite state and its local
credential store and starts the authenticated loopback Control Plane.
The host reports OBSERVING, not RUNNING. The default port is 8766.
No automatic recovery, scheduling, dispatch, or worker shutdown runs in
this state; command POST requests do not reach the mutation service.
The existing query services expose status, health, resources, drivers,
driver-providers, workers, scheduler, goals, completions, actions,
assignments and plugins. Existing identifier-based queries are also
available: driver, driver-provider, worker, scheduler-request, goal,
goal-plan, goal-actions, goal-milestones, goal-completion, action,
milestone, milestone-verifications, assignment, plugin and
plugin-capabilities. They use the same authenticated read-only API.
The local operator can also run `nova10 action-authority ID --app-root PATH --python PATH`.
This read-only diagnostic projects an existing SQLite record through the selected
local Python interpreter and evaluates scope in Rust. It does not use the HTTP
API, claim an action or authorize execution. A returned assessment is not an
execution permit; the output always states execution_enabled=false. The
query also reports the observed primary claim state and action/goal revisions.
It does not reserve, renew, reclaim or authenticate a worker. The existing
SQLite action update requires a strictly increasing compare-and-swap revision.
Mutating commands are not exposed by the canonical CLI. Resource queries may call the existing local GPU inventory
tool. These are read-only API queries, not a read-only filesystem session.

The foreground run waits until interrupted; --once starts, ticks and
stops. Before initializing SQLite or the local credential store, run
acquires an OS-held instance lock in the Nova10 data directory. A second
cooperating runtime using the same data root fails with
NOVA10_INSTANCE_ALREADY_RUNNING. The lock file is retained after exit;
the OS releases the lock when the owning descriptor closes or process exits.
This is not a worker admission or filesystem sandbox. Startup JSON reports the actual bound host/port and execution_enabled=false.
The observation-ready event is emitted only after the existing authenticated
client successfully reads the runtime status and goal list from the bound
endpoint. A readiness failure reports NOVA10_CONTROL_PLANE_NOT_READY,
cleans up the host/server and returns a nonzero exit. This does not qualify
worker execution or all repositories.
The bundled worker profiles resolve to goal_worker.py and plugin_worker.py
using the same selected Python interpreter. No NOVA10_GOAL_WORKER or
NOVA10_PLUGIN_WORKER environment command is required for the bundled
configuration. Missing scripts or changed bundled launcher profiles fail
configuration checking. Custom launcher profiles are not supported by the
canonical bundled flow. Automatic execution is still disabled.

An opt-in development build forwards the existing native proof feature:

```sh
cargo build --locked -p nova10-cli --features experimental-auth
```

In that build, the same `nova10 run` and `run --once` perform a native
startup diagnostic for both bundled worker entrypoints (proof, three fresh
challenge/MAC heartbeats, direct-child and reader cleanup) before starting
the existing Python observation application. A failed diagnostic stops
startup with a nonzero exit; unsupported platforms fail closed. The
success message explicitly states `execution_enabled=false`.
The default build, `check-config`, and read-only queries are unchanged.
This does not authenticate a subsequent normal RPC worker or authorize
execution. Native startup integration is not yet qualified.
The normal bundled worker observation startup validates configuration and
registration paths (and the plugin context descriptor), but does not import
or initialize the execution composition, provider adapters or secret store.
Only authenticated HELLO, HEARTBEAT and SHUTDOWN are available; execution
factories are retained for future native admission.
Failures identify their stage (dependencies, configuration, composition,
control_plane_bind, runtime_tick or shutdown); configuration errors can
identify the failing component. Port conflicts and SQLite initialization
errors have distinct codes. Cleanup failures produce a nonzero exit.
Raw exception contents are not printed by the bootstrap. Unix run replaces the Rust launcher with the Python process;
Windows waits for the foreground child. Full Windows console shutdown,
socket binding and application lifecycle have not been verified.
Do not use this draft for production or point it at Nova9 data.

[Architecture](docs/architecture.md) | [Foundation acceptance](docs/foundation.md)
