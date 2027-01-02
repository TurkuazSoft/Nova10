<!--
Dosya Yolu: REPO_ROOT/docs/searxng-candidate.md
Amac: Yerel Web Search provider aday davranisi
Modul - Markdown | BURAK DEV STANDARD
-->
# Yerel SearXNG adayı

Resmî [SearXNG Search API](https://docs.searxng.org/dev/search_api.html)
(1 Ocak 2027 kontrolü) bir arama sorgusunu `/search` üzerinden form
verisiyle kabul eder. JSON seçeneğinin instance ayarlarında etkin
olması gerekir; aksi durumda HTTP 403 dönebilir. Sorgu, yerel SearXNG
instance'ının seçilmiş dış arama motorlarına iletilebilir: bu nedenle
yerel bağlantı kullanmak arama sorgusunun tamamen çevrimdışı kalacağı
anlamına gelmez.

İlk aday mevcut Ollama sağlayıcısını değiştirmez. Sadece yönetici
tarafından açıkça doğrulanacak, önceden bilinen yerel SearXNG servisi
için `127.0.0.1:<port>` ve sabit `POST /search` yolu. Port bir tamsayıdır;
URL/host/proxy/redirect, başka kullanıcı verileri, otomatik query
oluşturma, API anahtarı, model komutu ve kaynak sayfasına otomatik
erişim yoktur. HTTP gövdesi yalnız sorgu ve JSON format parametresi.
Mevcut revocable arama yaşam döngüsüne (deadline, socket abort)
uyumlu aday fonksiyon; yanıt limiti 64 KiB, en fazla 64 aday satır,
yalnız 3 geçerli benzersiz HTTPS kaynak; başlık ve snippet ayrı
sınırlandırılır. Sonuç metadata alanları yürütülmez veya model talimatı
olarak değerlendirilmez.

Gerçek loopback HTTP sentetik fixture ile Türkçe form, JSON, kaynak
filtreleme, 403/429, yönlendirme reddi, boyut ve malformed body,
iptalde socket kapaması, timeout ve mevcut Ollama regresyonları.
Henüz gerçek SearXNG instance/harici provider testi yok. Mevcut
Yönetim Merkezi'nde ayrı Web Search provider seçimi ve gerçek yönetici
yetkisi, kullanıcının tek sorgu onayı, explicit egress uyarısı, revoke
ve sayfa okuma SSRF sınırları sonradan birlikte bağlanacak. Genel
kullanıcıya yapılandırma yetkisi veya product authority verilmez.

## Host-admitted workspace integration candidate

Exact prior adapter CI 53044856403 on fcae0074 passed all six jobs;
the three downloaded artifacts retain the tested platform boundaries.
The next candidate connects the existing WorkspaceResearch lifecycle to
the local adapter. A trusted Python host constructor can supply one
pre-admitted numeric loopback port; the existing product composition
does not supply it by default. No web route may set or change the port,
URL, host or management policy. The paired user can only select a
server-advertised provider for the session, then explicitly send one
query. Provider changes, session revocation and trusted host withdrawal
cancel an active request and fence late results; the existing Ollama
credential path remains unchanged. The UI only offers the local option
when the server advertises it and labels potential external search
egress. No chat, selected source, cookie, key or other data is sent to
SearXNG; no settings or results are persisted automatically.

The real local HTTP fixture exercises the current authenticated
controller, CSRF, session reissue, exact Turkish query, old provider
parity and withdrawal/switch/logout during an actual socket request.
A separate browser smoke scenario uses the exact same controller and
fixture. A paired workspace is not web-admin or native owner. Actual
native/admin-host configuration, ownership of a real SearXNG daemon,
portable service management and live provider testing remain separate
acceptance steps. The default product composition and release are
unchanged.

Developer validation: 29 focused Python and registry tests, locked WebUI build,
56 WebUI unit cases, static contracts and both actual paired Chromium browser
scenarios passed against synthetic providers. The browser binary was obtained
from signed Debian security packages in an isolated test directory, no system
installation. First npm attempt lacked a writable cache; clean isolated cache
and unchanged lock resolved it. Real SearXNG upstream and product admin still
NOT_RUN.


## Real upstream process, offline qualification (Linux QA only)

SearXNG upstream [66aa12c6](https://github.com/searxng/searxng/tree/66aa12c6f5fa1a76d4be1918c6c1cd296f18a749)
(tree dd5eea632f112f250b2e82284df7390cc594a857) is unmodified.
The Linux x64 Python 3.12 QA environment uses the 35 hash-locked wheels
in `tools/searxng-qa/requirements-linux-py312.lock`. A separate, explicit
developer-only harness launches the actual upstream WSGI application
using a host-owned inherited IPv4 loopback listener, only the upstream
read-only SQLite engine and synthetic two-row database. It exercises
the real Nova10 paired HTTP search without storing the query or
result, refuses client port/admin input and missing CSRF, and stops
the owned child after withdrawing the provider.

Important qualification finding: even when all plugins are disabled,
the upstream initialization attempts to fetch ClearURL tracker rules.
An offline-engine setting alone is therefore not an offline security
boundary. The QA guest loads a Linux seccomp filter before upstream
import, denying new socket and connect syscalls (also io_uring_setup);
actual IPv4/IPv6 socket and connect probes fail with EPERM. The fresh
cache startup reports the blocked ClearURL retrieval. Werkzeug requires
a temporary socket when adopting an inherited descriptor, so only the
empty listener adoption occurs before filtering. No SearXNG code is
modified. QA authority is not production admin, Windows portable
service management, full process isolation, or live provider approval.

Reproduce in a clean sibling workspace, no global install:

```sh
git clone https://github.com/searxng/searxng.git searxng-upstream
git -C searxng-upstream checkout --detach 66aa12c6f5fa1a76d4be1918c6c1cd296f18a749
uv venv .searxng-qa-venv --python 3.12
uv pip sync --python .searxng-qa-venv/bin/python --require-hashes tools/searxng-qa/requirements-linux-py312.lock
.searxng-qa-venv/bin/python -m tools.verify_searxng_daemon_candidate --upstream searxng-upstream --receipt searxng-qa-receipt.json
```

The upstream application is AGPL-3.0-or-later; this QA is not a bundled
distribution. Before any packaging, review licenses/notices, runtime
integrity and product authority. No live provider search, Windows
service or native owner credential admission was tested.


## PostgreSQL native owner admission candidate

The same existing research service and HTTP routes support an explicitly
pre-admitted, local-only instance in the PG owner controller. Construction
without durable owner admission is rejected; the host owns the exact numeric
loopback port and the browser cannot select a URL, port, cloud/API key or
privilege. Status and configuration check native observation and enrollment;
a bounded request rechecks owner before provider I/O, at a polling interval
while blocked and before returning results. Loss revokes only that binding,
aborts the owned socket and never discloses a stale result or changes the
next owner's configuration. Existing paired SQLite/Ollama flow is unchanged.
No model calls, persistent setting, backup data or automatic external search.

The existing PG owner fixture exercises actual HTTP and DB with an isolated
local HTTP provider, exact Turkish query bytes and no header/extra context,
native observation change, durable enrollment revoke, logout and withdrawal,
A/B backup equality. The developer-only upstream verifier can also call a
fixed PG fixture while retaining the verified offline daemon listener
(`owner_fixture` callback, explicitly set `NOVA10_SEARXNG_PG_QA_PORT` only for
the rootless synthetic PG harness). This is not product configuration.
Product host opt-in, management settings and real native UI, external
engines, physical PC, portable Windows daemon custody remain separate gates.


### Session-scoped provider display

The existing chat research panel now uses the server-advertised provider
list. Explicit local-only or empty lists never render the cloud credential
form; only the prior exact Ollama response without a list retains legacy
behavior. Opening and a four-second status check refresh admission; a
changed or unavailable selection drops visible transient results, with
another status check before displaying a returned search. Closing the
panel discards its transient query and results. Search and source insertion
remain separate explicit actions; already user-inserted draft text is not
silently edited. This change does not start or install a provider, enable
a native production route, grant admin access or send a query by itself.
The local-only state contract is covered by Node tests; actual paired
browser withdrawal and close/reopen have a dedicated regression (native
browser execution still required).

## Windows portable input stage (QA, not native acceptance)

The optional Windows x64 candidate uses CPython 3.14.11 embedded and a
separate exact 36-wheel Windows lock (including Colorama). Linux's original
35-wheel lock is unchanged. All upstream runtime files are verified against
the exact Git tree, wheel RECORD coverage is verified before extraction, no
`.pth` or installer scripts run, and each wheel's notices remain in place.
The embedded Python path excludes system/user site-packages. No system PATH,
installer, model/provider enablement or new application entry point.

The pinned upstream has an unconditional Unix-only `pwd` import in
`searx/valkeydb.py`, even when Valkey is disabled. The isolated Windows patch
only changes that diagnostic: imports and logs retain Unix behavior; the
Windows failure reports a generic error without account identifiers. No
fake module, Valkey connection, provider credential or network capability.
The upstream archive-supported `searx.version_frozen` is generated from
the exact Git source identity with the patched-version marker, so startup
does not require Git or spawn a Git subprocess. Its source is retained
alongside the patch; the future host must set only a private process PATH.
The complete unmodified upstream source archive and exact AGPL patch are
retained separately; distribution and licensing approval are **not**
asserted. This staged candidate and the developer guest are excluded from
the normal Nova10 package.

Developer reproduction: exact clean upstream checkout, official pinned
embedded Python ZIP and the wheels downloaded against
`tools/searxng-qa/requirements-windows-py314.lock`. Then run
`python -B -m tools.verify_searxng_windows_inputs --upstream <checkout> --cpython <zip> --wheels <directory> --output <fresh-absolute-directory>`.
The stage verifies every file by manifest, refusing changed pins and
overwrites. On Linux the exact Windows inputs produced 4,508 files,
621 upstream runtime blobs, 3,807 wheel RECORD hashes, and all 36 wheel
notice groups. The separate source and patch are retained, not launched.
Actual Windows import, AppContainer + single-process Job, no network
capabilities, startup egress probes, bounded WSGI request/receipt and
real upstream search remain separate required native gates. A host broker
should own only the fixed loopback HTTP listener; the isolated guest must
not require internet or private network capability. If Windows asyncio or
other upstream initialization cannot run without network, fail closed and
diagnose rather than granting access or disabling the kernel boundary.

A separate Linux developer qualification exercises the exact patched
upstream source from the staged Windows candidate using the original
35-wheel Linux environment. A fixed length-prefixed request enters the
real WSGI app directly (no guest HTTP socket), with a fixed loopback
REMOTE_ADDR and no forwarded identity. Kernel seccomp denies socket/connect
and execve/execveat before import; the owned fixture has a private PATH
without Git. The frozen upstream version avoids runtime Git discovery.
The actual Turkish OEM match, empty query, four invalid frames and
unchanged SQLite bytes passed. First direct WSGI invocation revealed that
upstream expects REMOTE_ADDR; supply the fixed local broker identity, never
caller-supplied forwarding data. The startup ClearURL attempt was again
blocked by the kernel.

This does **not** implement the Windows broker or grant network access.
The native Windows AppContainer + Job fixture remains the next gate,
including an actual Winsock egress refusal probe and Windows asyncio
compatibility, immutable runtime, child reaping, bounded output, denied
capabilities and no user-supplied host or path. Existing Linux daemon
acceptance is unchanged. For the explicit Linux fixture use
`python -B -m tools.verify_searxng_stdio_candidate --upstream <checkout> --staged <fresh-stage> --manifest-sha <trusted-manifest-sha> --receipt <fresh-json>`
in the exact isolated Linux 3.12 environment.

### Native Windows dependency preflight

Before importing the pinned upstream, the explicit Windows CI case
`python -B -m tools.verify_searxng_windows_probe` verifies the exact official
CPython 3.14.11 archive, stages a disposable private runtime and uses the
existing native AppContainer/Job custody with no network capabilities.
A real host-side loopback positive control must work; the guest must receive
WSAEACCES both before and after the event-loop experiment, leave its input
and runtime unchanged, and be unable to spawn even the fixed interpreter.
The 25-second Job deadline bounds native initialization and child cleanup.

The real default Proactor event loop is created, exercised and closed without
changing its socket implementation or policy. A WSAEACCES at construction
is a specific incompatibility result, not permission to enable networking;
any unexpected exception, timeout, successful connection or missing receipt
fails the diagnostic. Only a verified `proactor_ready` allows the next fixed
WSGI experiment. Both possible diagnostic receipts explicitly mark upstream
execution NOT_RUN and product authority false. This new gate does not alter
the existing PDF acceptance or enable a user/provider route. Native receipt
is pending until the exact Windows workflow runs.
The exact 39-file probe inventory was reproduced from the official archive
on Linux (SHA-256
`d418ff6c6a8d3bb659046517822e0ddfd1e3a3f9b5178afa1c181a45bae7182c`);
the Windows-target Rust typecheck and Clippy passed. These are preflight
inputs and compile checks, not actual Windows execution.

#### First real Windows diagnostic and corrective gate

Foundation 53199695481 / exact 3fd67ba failed the fixed native diagnostic
before entering the event loop (Windows test 164743749714, exit 15;
`SEARX_LOOPBACK_UNEXPECTED None`). The prior implementation required
WinError 10013 unconditionally, but the established native
`windows_coding_probe_payload.py` and `windows_token_probe.py` explicitly
distinguish a real timeout from WSAEACCES; timeout is NOT qualified policy
denial. The first receipt does not reveal exception type or errno, so it
does not prove which occurred. The corrective diagnostic captures those
bounded numeric/type fields, identifies actual TimeoutError separately,
and retains the old failure for unexplained errors and accepted connections.
The host also repeats the successful real loopback positive control and
read-only native AppContainer no-exemption check before/after, using the
existing NetworkIsolationGetAppContainerConfig query. No firewall or
capability configuration is changed; profile ID is private. Both
observations must be WSAEACCES for the explicit loopback-denial label.
Timeout is explicitly TIMEOUT_NOT_QUALIFIED, even if the real default
Proactor loop can initialize, and does **not** qualify upstream Windows
execution. Any loop creation timeout or unexpected error still fails.
The diagnostic receipt schema is v2 to prevent reinterpretation of v1.
Corrected 39-file exact official CPython stage inventory SHA
`3d378697f44f27db7cce81c6efa39ef7f3a4dbd0117269f774e7ff6cbc4ee692`.
