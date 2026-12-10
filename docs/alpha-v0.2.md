<!--
Dosya Yolu: REPO_ROOT/docs/alpha-v0.2.md
Amac: Kullanilabilir ilk AI alpha kapsam ve kabul kriterleri
Modul - Markdown
Version: 0.1.0
Aciklama: Side-effect-free chat, provider ve dagitim asamalari
Bagimli Oldugu Katman: Documentation
-->
# NOVA10 v0.2 Alpha

Status: draft; no release. Based on foundation commit 742177b.
Foundation and BILGE branches remain independent. No security gate is relaxed.

## Milestones

1. CLI chat contract, bounded input/output and deterministic offline fixture.
2. Provider interface and explicitly selected local inference provider; no automatic downloads, discovery of secrets, shell or tools.
3. Interactive multi-turn chat with explicit context limits and cancellation.
4. Optional BILGE provider after its independent integration review.
5. Windows/Linux CI, documented local smoke tests and portable alpha artifact after approval.

## Acceptance

- One canonical CLI: nova10. A user can select a supported provider and receive a text response.
- Offline fixture is explicitly labeled, not an AI model and not evidence of real inference.
- Real inference is separately tested with an explicitly configured provider/model, actual Turkish prompts and clear error states.
- User prompts and model output are data only. No shell, tool dispatch, filesystem writes, secret access, background work or model-initiated network actions.
- Explicit user-configured provider communication is distinct from model-granted network authority. No unreviewed dependency, credentials in source or silent external traffic.
- Bound prompt and response size; reject malformed input; no hidden fallback to another model.
- Production task execution remains blocked pending sandbox, identity, capability and durable admission qualification, including the separate TPM work.
- No release/version bump or merge without approval.

## Current evidence

The offline CLI fixture and local Ollama adapter are implemented. The adapter
uses the trusted host-selected Python executable, fixed embedded script and
127.0.0.1:11434 only. It does not grant execution authority.

CI 48158732249 at 08b6452 failed rustfmt; dependency review passed. Formatting
was corrected at be44daa and c54032b. CI 48225701105 at c54032b reached the
existing CLI help regression and failed; 86d830a restores the original usage
contract rather than relaxing the test. The Python HTTP contract fixture was
run locally on Linux using source copies whose git blob hashes matched
241ee0320c0d5cf93c52343919f3d97e6f1c8809 and
f6edd108cf08583bea8ded36a0ccbb8fa9aa2fa7: 3/3 tests passed. New full Rust CI
is not yet verified. No local Rust toolchain or reachable Ollama endpoint
was available for actual inference verification.

## Explicit live model smoke test

After separately starting a trusted local-only Ollama server with a model
already installed, build the canonical CLI. Example on Windows PowerShell:

```powershell
cargo build --locked -p nova10-cli
$python = (Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$binary = (Resolve-Path ./target/debug/nova10.exe).Path
& $python -I -S crates/nova10-cli/tests/ollama_live_probe.py --binary "$binary" --model qwen2.5:3b
```

On Linux select the built nova10 executable without .exe. For custom Cargo
target directories supply the actual trusted absolute binary path. Select a
model already available on the configured local-only server. The opt-in
probe sends a fixed Turkish question via the actual CLI and checks a
non-fixture reply containing Ankara. It performs no model download or retry,
and does not certify inference authenticity or Turkish language quality.
It is not part of mandatory hosted CI because no actual model is assumed.
Real model smoke: NOT RUN.

## Interactive conversation

CI 48226028757 at a989fc7 passed both Windows and Linux verification and
dependency review. Interactive mode was added after this verified baseline;
its new CI is pending verification.

```powershell
cargo run --locked -p nova10-cli -- chat --interactive --provider ollama --model qwen2.5:3b --python "$python"
```

Each line is a new user message. The Rust host retains at most eight successful
turns and 32768 UTF-8 bytes of combined user/assistant text. Each prompt is
limited to 4096 bytes and each reply to 16384 bytes. If the limit is reached
(including a reply that would exceed the limit), the turn is not retained;
the user must shorten the next input, use /reset or exit. No silent eviction.
History is not persisted to disk; /reset discards it from the session
without claiming secure memory erasure or erasure from the external server.
/exit and EOF close the session between requests. In-flight cancellation
is not qualified; the existing request deadline remains in force.

The embedded Python adapter receives bounded NOVA10-CHAT/1 frames: one odd
message count (1 through 15), then big-endian u32 byte lengths and UTF-8
contents. Roles are assigned by position; user text cannot supply role
metadata. The adapter validates the entire frame before sending a text-only
request to the selected local model. No tools, execution authority or
provider fallback. Existing single-turn CLI syntax remains supported.
New tests cover history framing, exact ordered HTTP messages, malformed
frames, context limits and local reset/exit controls. Actual model memory
quality and the new cross-platform CI have not yet been verified.

## Read-only model inventory

At 6db89ce CI 48229576007 passed Windows and Linux platform verification;
dependency review was pending at inspection. The new inventory slice uses
Ollama GET /api/tags on the existing fixed loopback endpoint. The canonical
CLI explicitly selects the trusted Python executable and Ollama provider:

```powershell
$python = (Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
cargo run --locked -p nova10-cli -- models --provider ollama --python "$python"
```

A successful response indicates a reachable compatible inventory API, not
authentication or inference readiness. Only supported explicit NAME:TAG
entries are displayed, in deterministic order, up to 120; unsupported names
(including cloud-like names and namespaces) are omitted. An empty compatible
list is distinct from an error. Malformed records, duplicate supported tags,
oversized lists and non-200 responses are rejected. Rust validates the exact
bounded NOVA10-MODELS/1 adapter output before displaying tags. Select a tag
explicitly with the existing chat --model argument; no automatic fallback,
pull, deletion or model loading occurs. The server must independently be
configured for local-only operation. Model names alone do not establish this.
Four new Rust/Python tests cover argument parsing, inventory framing, exact GET
and filtering, and rejection cases. New CI and live server tests are NOT RUN.
API reference: https://docs.ollama.com/api/tags

## Explicit model preference profile

A trusted user may keep a reusable model selection in a small local text
file (UTF-8, LF or CRLF, at most 256 bytes):

```text
NOVA10-PROFILE/1
model=qwen2.5:3b
```

Use an existing file selected explicitly by its absolute path:

```powershell
$profilePath = (Resolve-Path ./model.conf).Path
cargo run --locked -p nova10-cli -- chat --interactive --provider ollama --profile "$profilePath" --python "$python"
```

No automatic discovery, write, update or fallback. The model is validated
by the same Rust tag validator as direct selection. The profile cannot
configure an executable, endpoint, credential or authority. Python remains
an explicit trusted argument. Relative paths, non-regular files and malformed
or additional fields are rejected. A trusted directory is required; file
metadata checks are not race-free hostile path protection. The existing
--model selection remains supported. Three new tests cover LF/CRLF, invalid
profiles and actual file selection. New profile CI not yet verified; real
model smoke remains NOT RUN. No production release or version bump.

## Windows portable Alpha QA artifact

CI 48230437421 at a21cc08 failed on rustfmt before the functional checks;
9619667 applies the reported formatting correction without relaxing tests.
The existing CI workflow now has an Alpha-branch-only Windows x64 packaging
job after both platform verification and dependency review succeed.

The job builds the locked release-profile canonical CLI (not a GitHub
Release), creates a ZIP with nova10.exe, TEST-README.txt and manifest.json,
and verifies the exact inventory, SHA-256 hashes and PE machine type.
It extracts and executes the binary from a path with spaces and Turkish
Unicode characters using a different working directory. Version, help,
Turkish fixture output and rejected execution command are checked.
The manifest records the actual checked-out source SHA (which can be a PR
merge commit), PR head SHA, CI run, version, architecture and Rust toolchain.
The outer verification record includes ZIP size and SHA-256. The artifact
upload is pinned and retained for seven days.

This is an unsigned test-only artifact, not an installer or a production
release. No Python, Ollama, models, GUI or credentials are bundled. Fixture
mode requires no Python or Ollama; actual inference requires separately
configured trusted dependencies. Windows package build, extraction smoke,
upload and real inference remain unverified until actual CI or local evidence
is available. Do not publish a download link until the artifact exists.

## Verified portable baseline and end-to-end acceptance

CI 48230881554 at 01cf7fb passed Windows, Linux, dependency review and
Windows artifact generation. Artifact 16250426345 was uploaded with size
169679 bytes and SHA-256 outer ZIP digest
c51b94658599e57c96494966fa461dcdb5f5308b0cb27ea5008d14692b734c4f.
This is the previous verified baseline, not evidence for later commits.

New required CI contract test invokes the actual built nova10 binary on
both platforms against an exclusive synthetic loopback HTTP listener on
port 11434. An occupied port is a failure, never permission to contact an
existing Ollama server. It checks exact GET inventory and POST history,
reset, exit, tool-response rejection, and no retries. This tests the actual
Rust/Python process and transport chain, not real model inference.

The opt-in live model probe now checks a Turkish factual answer and an
unpredictable synthetic token remembered across two turns. The probe is
included in the next unsigned Windows QA ZIP, with integrity metadata.
It requires a trusted local-only Ollama server and separately installed
model and Python. No automatic model download, no external traffic by
Nova10, and no hidden fallback. A failed or noncompliant model answer is
not a transport PASS; these smoke prompts do not establish general quality.
New CI and actual inference: NOT RUN at documentation time.

## GUI design gate (not implemented)

GOAL: expose the already established text-only conversation flow in a
Windows desktop UI. The canonical nova10 CLI remains the single authority
boundary. A future explicit GUI mode may use a thin trusted presentation
adapter; it must not implement a separate inference path, start arbitrary
commands, bypass provider selection or duplicate execution policy. No new
standalone launcher, external GUI dependency or second ZIP in this slice.

Before implementation, qualify a bounded machine-readable reply contract
that preserves complete multiline replies and distinguishes errors,
resets and end-of-session. Keep user input/model replies as text only;
no model-controlled UI actions. Show actual CLI version in the header,
explicit provider/model, connection state and request progress. Keep
GUI responsive while a request is active; do not claim cancellation until
child cleanup is verified. Test genuine window rendering on Windows,
including Unicode, model selection, error states and close behavior.
GUI technology choice and implementation remain pending; the CLI test
artifact and current authority boundaries are unchanged.

## Presentation protocol v1 (implemented, CI pending)

CI 48234414592 at 42846a8 passed the Windows and Linux platform checks,
actual CLI synthetic HTTP test, dependency review and Windows QA packaging.
Artifact 16252361799 is the verified prior baseline (171556 bytes,
outer SHA-256 547fe12322b0730da809fd4f9aaf4de15917578c078ce971c50c99b8456ae619).

The existing canonical chat command now supports explicit presentation mode:

```text
nova10 chat --interactive --framed --provider fixture
nova10 chat --interactive --framed --provider ollama --model NAME:TAG --python ABSOLUTE_PATH
```

This is a machine interface, not a second chat engine. Standard output starts
with the exact ASCII NOVA10-UI/1 followed by LF, then frames. Both directions
use a big-endian u32 body length (including one-byte kind), followed by the
kind and UTF-8 content. Input frame length 1..4097; output length 1..16385.
Input kinds 1=prompt (nonempty, single-line, no controls), 2=reset (empty),
3=exit (empty). Output kinds 1=complete reply, 2=reset acknowledged, 3=end,
4=stable error code, 5=ready (actual package version, LF, provider name).
READY means a local session was created, not that the server is reachable.
Clean EOF at a frame boundary produces end; truncated/oversized/unknown
frames produce INVALID_REQUEST and terminate with exit code 2. Provider
errors produce PROVIDER_FAILURE and terminate. CONTEXT_LIMIT is recoverable
with reset or exit. Output I/O failure terminates. No error includes prompt
or provider diagnostics. Controls are not recognized in message text;
multiline replies remain one frame even if they contain /exit. The existing
human-readable mode remains unchanged. No in-flight cancellation or window
render qualification is claimed.

Four Rust regression tests and a new actual CLI synthetic HTTP scenario
cover frame length, malformed inputs, typed controls, exact byte output and
multiline model responses. New CI: NOT RUN at documentation time. Real model
inference and actual GUI implementation/render remain open.

Next GUI slice: evaluate a thin desktop presentation client (e.g. standard
library Tk where available) against this protocol, with a single request in
flight, explicit model and interpreter selection and orderly session close.
No extra executable, inference path, new package channel or unreviewed
runtime dependency is approved by this document.

## Windows desktop Alpha implementation

At 9200ab1, CI 48276694652 failed rustfmt on framed.rs and tests/cli.rs.
The reported differences were corrected at f47cd8e and 81bec6e. This does
not establish that the new protocol tests passed.

The canonical nova10 executable now embeds a trusted Python standard-library
Tk presentation client. Windows-only for this Alpha slice. No separate GUI
executable, additional package channel or dependency lock change. Start with
an explicitly trusted Python installation containing Tk:

```powershell
$python = (Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
.\nova10.exe gui --python "$python"
```

The window reads the version from the canonical build metadata, permits
explicit fixture or Ollama selection and an installed NAME:TAG entry, and
shows a text-only conversation and request status. Fixture is visibly
labeled as non-AI. A worker owns the actual framed CLI child; only one request
is outstanding. GUI actions use typed reset/exit; model replies are text.
No new inference path or direct network calls in the GUI. No automatic
model discovery or pull in this GUI slice; the existing CLI inventory command
remains available. Provider errors close the session; user may restart.
Window close during an active request waits for completion and then requests
orderly exit. No in-flight cancellation, hostile-process containment or
server-side erasure guarantee. The GUI requires Python/Tk even in fixture
mode; the existing CLI fixture remains standalone. External trusted Python
is not bundled; real inference still requires local-only Ollama and model.

The portable package smoke gate now invokes the real relocated executable
with gui --python ABSOLUTE_PATH --smoke. It requires a mapped Tk window,
actual version header, exact Turkish fixture reply in the text widget,
reset to empty transcript and successful session close. The smoke mode
never contacts Ollama. The outer package test records GUI PASS only after
that command succeeds; missing Tk/display or timeout fails artifact
creation. Actual Windows GUI rendering, new Rust protocol tests and the
new artifact remain NOT RUN until CI evidence exists. Live model testing,
model selection from GUI inventory and in-flight cancellation remain open.

## GUI model selector and session switching

At 99aa3ed, CI 48277668391 passed the Windows and Linux platform jobs.
Dependency review and desktop packaging were not yet verified at the start
of this slice. Do not treat platform build/test PASS as a window smoke PASS.

The existing desktop window now exposes an explicit read-only refresh for
Ollama models. A worker invokes the same canonical models command through
an absolute trusted binary and interpreter. It parses the bounded existing
CLI output, validates exact sorted unique compatible tags and distinguishes
empty inventory from failure. No direct network client in Tk, automatic
refresh, automatic model selection, pull, deletion or fallback. Refresh
clears the previous selection; the user selects a listed tag or enters a
supported tag manually. Refresh is available only with Ollama selected and
no active session. While inventory is pending, controls remain disabled;
closing waits for the request to finish. The command uses the existing
Rust adapter deadline and an outer 140-second guard; descendant containment
and active cancellation remain unqualified.

An explicit session stop sends the typed exit event and waits for the CLI
child to exit. The window remains open and provider/model controls become
available again. New sessions clear the displayed transcript; no persistence.
The GUI fixture smoke now also requires restoration of the idle controls
following session stop. The existing synthetic HTTP integration probe
checks the GUI inventory parser (valid, empty and malformed cases), then
invokes the actual canonical CLI refresh worker against its exclusive
loopback server for success and failure. No live model is involved.
New CI, actual model-selector rendering/interaction and real inference
remain unverified. No production release or additional runtime dependency.

## GUI usability and explicit model smoke

At bf1f83c, CI 48278517933 passed Windows and Linux verification, including
GUI model inventory worker contract tests. Packaging and dependency review
were not yet verified at the initial inspection. Earlier GUI artifact
16269414176 at 99aa3ed passed actual Windows window smoke and packaging.

The desktop window now retains a separate active provider/model identity
label (including permanent FIXTURE - not AI indication during fixture
sessions), a UTF-8 prompt byte counter and an explicit Modeli test et action.
Only an active Ollama session enables that action. It submits one fixed
Turkish question through the same framed conversation path, displays the
actual reply and labels the answer check PASS only for Ankara (case and
surrounding whitespace ignored, optional final period/exclamation mark).
This is an answer smoke, not model authenticity or broad language-quality
proof. It consumes a normal conversation turn, remains in the current
in-memory transcript and never automatically runs or switches providers.
Use a fresh session for a clean test; the local model must be configured
and installed separately. The longer two-turn live memory probe remains
available in the QA package. No live-model PASS is claimed.

Fixture window smoke additionally checks the permanent non-AI label,
disabled live-test button, cleared input byte counter and idle identity
restoration. The existing synthetic integration probe checks strict answer
classification, including rejection of fixture-marked and incorrect replies.
New GUI CI and real inference: NOT RUN at documentation time. No production
release or dependency change.

## GUI conversation-memory smoke and appearance

CI 48279151166 at 990fabb passed Windows, Linux, dependency review and
the relocated Windows desktop fixture smoke. Verified previous artifact
16270753802 (181665 bytes), outer artifact SHA-256
c1e12a5653e6a43ae8e245dda8ad7a190ed97002d78803723a47ae89ad49ffe7.
This is not evidence for later commits or real inference.

The existing Modeli test et action now requires a fresh Ollama conversation
and explicitly initiates three normal turns: Turkish capital question,
acknowledgement of a fresh synthetic random token, then recall of that token.
The strict answer checks stop on the first mismatch, context failure or
provider failure. No automatic retry, provider change, model download or
second inference path. A window close prevents subsequent test turns after
the current request returns. A PASS indicates only these three answers,
not general intelligence or authenticity. Test content is displayed in the
normal in-memory transcript; the test consumes three of the eight turns.
The synthetic integration probe checks success, failure at each step,
invalid token rejection, and the actual GUI session worker with exact
ordered HTTP context and clean exit. Synthetic results are not live AI.

The existing window adds light/dark chat appearance and 11/13/15/17 point
chat font controls. Choices affect only the transcript presentation and
last only for the current window; no filesystem writes. The existing
Windows smoke checks the actual transcript background and font after
switching appearance and then restoring defaults. No new dependencies.
Latest build, regression tests, window smoke and packaging remain pending
verification. Real local model test NOT RUN: requires an independently
configured local-only Ollama and installed model. Do not merge or release
without approval.

## Explicit persistent appearance preferences

At 64ccead, CI 48329481194 passed Windows, Linux, dependency review and
relocated desktop smoke. Artifact 16298051661 (182958 bytes), outer artifact
SHA-256 40f760de01c78c9b4ad7a3ee95e4764da99165755d8eff2cff6d4d55e2c47720.
These are previous baseline results, not proof of later commits.

The existing desktop appearance bar offers explicit Open/Save settings
dialogs, available only when no session/request is active. The user selects
a trusted local .conf path. The exact versioned ASCII format is:

```text
NOVA10-APPEARANCE/1
theme=dark
font=11
```

Theme is dark or light, font is 11, 13, 15 or 17. LF and CRLF are accepted.
Other versions, extra fields, invalid values and files larger than 128 bytes
are rejected. No chat history, provider, model, executable, endpoint or
credential is saved. Existing unrelated or malformed files are not replaced.
An existing valid appearance file requires the Save dialog overwrite
confirmation. The writer stages and flushes a temporary file in the same
directory before replacement. Absolute local paths are required; parent
and final link/reparse metadata checks reject known redirections. This is
not race-free hostile directory protection, not concurrent update locking
and not power-loss durability qualification. Select a trusted writable
configuration directory outside the read-only application installation.
There is no automatic config discovery or automatic write.

An explicit startup path can restore a previously saved appearance file:

```powershell
.\nova10.exe gui --python "$python" --preferences "$preferencesPath"
```

Both paths must be absolute. Invalid/missing appearance files produce a
visible warning and safe default presentation; no provider automatically
starts. The default GUI invocation remains unchanged. CI smoke mode does
not use an external user preference path. The synthetic integration probe
checks codec, real save/load/update under Unicode paths, malformed and
unrelated-file protection and Linux symlink rejection. The real Windows
fixture window smoke additionally exercises saved appearance restoration
in a temporary directory. Startup argument parser has regression coverage.
New CI, startup restoration across separate processes and live model
inference are not yet verified. No dependency or release change.

## Desktop startup readiness

CI 48342833042 at fb6e768 failed Windows/Linux rustfmt before functional
verification; dependency review passed and the packaging job was skipped.
The exact reported formatting difference was corrected at bd12714 without
changing test gates. The preceding verified artifact remains 16298051661.

The existing GUI now shows actual Python and Tk versions in a startup
readiness panel. Python 3.10+ is required. Missing Tk or an inaccessible
desktop is reported separately from unsupported Python and invalid paths.
The Ollama status starts unchecked; explicitly refreshing the model list
distinguishes pending, a successful compatible-model inventory, an empty
inventory and a failed inventory. A successful chat response updates
the observed connection state; a session failure reports an error. These
are last-observed states, not continuous monitoring or proof of local-only
model authenticity. Fixture is explicitly identified as non-AI. No auto
install, discovery, download, provider selection or network request on
startup. No second executable, launcher or package channel.

Acceptance: existing Windows fixture smoke must verify mapped runtime
version label and untouched Ollama status; synthetic integration tests
cover runtime version threshold and distinct inventory statuses. The
canonical CLI and appearance persistence checks remain mandatory.
New CI and real model inference are not yet verified. No release or merge.

## Three-theme desktop appearance and automatic schedule

CI 48361016964 at 0445f54 failed rustfmt on main.rs before functional
verification. Dependency review passed; packaging skipped. 8e87f03 applies
the exact reported formatting fixes. Previous verified artifact remains
16298051661 (64ccead).

The desktop implements the user-approved theme direction from DevStandards
draft PR 29, BURAK-THEME-001 (33f8925). The project remains pinned to the
existing approved v3.1.0 commit; the central draft is not merged here.
One Tk window shares semantic palette tokens for light, dark and Turkuaz.
Automatic (default) resolves light from 07:00 inclusive to 19:00 exclusive
in device-local time. The editable HH:MM schedule accepts overnight
intervals; equal or invalid times preserve the last applied schedule.
A 15-second Tk timer re-resolves local time, with no new network access.
Manual themes remain fixed; reset restores appearance only, including
font size and default schedule. Native OS title bar and file dialogs
remain native. Tk does not expose a qualified system-theme change adapter
in this slice; time mode is the sole automatic method. Full accessibility,
contrast, native dialogs, high-contrast and OS theme qualification remain
open; this is not a claim of complete BURAK-THEME-001 conformance.

Preferences v2 adds stable theme keys auto/light/dark/turkuaz, method=time,
light and dark HH:MM values. Existing v1 light/dark files remain readable
with the original manual theme and font preserved and default schedule.
Explicit saving migrates to v2. No automatic writes or discovery; invalid
file handling and trusted-directory assumptions are unchanged.

Tests cover all four selections, six default time boundaries, overnight
intervals, invalid/equal schedules, v1 migration, v2 persistence and the
existing real Tk window smoke with injected daytime/nighttime values and
all three palettes. Latest CI and actual clock/timezone/DST/resume
behavior remain unverified. Real inference remains NOT RUN. No release,
merge or dependency change.

## Windows GUI source delivery correction

CI 48362628467 at 3631951 passed Windows/Linux verification and dependency
review. The optimized Windows binary built successfully, but the relocated
GUI smoke failed with an unexpected CLI exit code. No artifact uploaded.

The embedded gui.py source is 38430 characters at that revision, exceeding
the Windows process command-line limit of 32767 UTF-16 code units even
before quoting and other arguments. The previous launcher passed the whole
source as a Python -c argument. This is a concrete launch defect, although
the previous CI did not preserve the precise child-launch diagnostic.

The canonical launcher now supplies a small fixed bootstrap argument and
sends the build-embedded UTF-8 source via stdin, closes the source pipe and
waits for the trusted interpreter. A 256 KiB source budget is checked before
spawn. The bootstrap compiles only this embedded source; no external script,
prompt or model response enters the code channel. Interpreter selection,
isolated flags, environment filtering, current executable identity and
GUI arguments remain unchanged. Source-delivery failure attempts direct
child cleanup and reports a typed error. This is not hostile-interpreter
containment or an independent GUI startup deadline.

The packaging smoke keeps all existing acceptance checks, including the
relocated window, preference round trip and theme switching. It now
reports the failing CLI command, exit code and recognized launcher error
identifier without dumping raw child output. A Rust regression checks
the source budget and short bootstrap contract. The exact Windows
root-cause resolution, real GUI smoke and new ZIP remain pending CI.
No release or merge. No additional dependency or executable.

## Verified three-theme Windows package and readability regression

CI 48364932131 at 808c2b6 completed all four required jobs successfully.
The Windows release binary was built and tested after relocation into a
Unicode directory with unrelated CWD. Actual Tk fixture window smoke,
appearance persistence, three manual palettes and injected automatic
day/night transition passed. Artifact 16314784210, 188961 bytes, outer
SHA-256 0fe262d50e4df66c0c7ca2e6ab4622e9a0bf416e634b009ec318c9224cb5f1df.
This verifies the source-delivery correction on the existing GUI path.
Artifact retention until 2026-12-16T17:46:03Z; unsigned QA only.
Real local model inference remains NOT RUN.

The next slice adds a themed vertical transcript scrollbar and moves the
existing session actions to a separate row to reduce horizontal crowding.
The minimum window height increases to 620; high-DPI and small-screen
layout are not fully qualified. The required platform probe calculates
sRGB relative luminance and checks ten semantic foreground/background
pairs in each of the three palettes (30 thresholds; normal text 4.5:1,
control/focus boundary 3:1). It rejects palette regressions, not a
substitute for a platform accessibility audit.

The Windows fixture smoke extends the existing theme and preference
round trip to check unchanged transcript, unsent UTF-8 draft, caret,
selection, current focus reference and mapped scrollbar. The existing
reset and close checks remain. New CI is not yet verified. OS theme
tracking, native dialog/high-contrast qualification, actual display
scaling and real inference remain open. No dependencies, alternative
entry point, release or merge.

## Verified readability checkpoint and strict local model probe

CI 48366424590 at 0147a92 passed Windows, Linux, dependency review and
relocated Windows Tk smoke with the transcript scrollbar and draft,
selection, caret, focus-reference and transcript preservation checks.
Artifact 16315372534, 189345 bytes, outer SHA-256
28e413e99fc8102a64c0ef90768b3aa984454d4102fcdc46ba9f7c1e18571eb5.
Retention until 2026-12-16T17:53:38Z; unsigned QA only.

The existing opt-in ollama_live_probe.py now uses the canonical framed
session and the same three Turkish prompts and exact answer criteria as
the GUI model test. It verifies the CLI version, protocol header, exact
provider READY, three separate reply frames, terminal EXIT and absence
of trailing data. Each reply is evaluated independently: Ankara with
optional terminal period/exclamation, TAMAM case-insensitive and exact
fresh synthetic token after trimming outer whitespace. Incorrect
answers, extra lines, wrong provider, error events, malformed/truncated
frames and trailing data fail. The total process timeout is 405 seconds.
This offline-batched probe submits all three prompts before validating
the returned transcript, unlike the interactive GUI which stops on its
first incorrect answer. There is no retry, download or provider fallback.
Output capture assumes the trusted canonical binary and its output bounds;
this is not hostile executable containment.

The existing required synthetic HTTP probe now executes this packaged
script's probe function against its own exclusive loopback fixture,
asserts the three ordered model requests, compares the GUI/CLI prompts,
and exercises eight negative framed transcript cases. The existing GUI
smoke and packaging gates remain unchanged; the package guide describes
the strict three-step test. Latest commit CI is not yet verified.
No live model inference, authentication, general Turkish-language quality
or production qualification is claimed. No new dependency, entry point,
release or merge.

## Verified strict model probe and Windows Tk model workflow

CI 48367688986 at b096f18 passed all four required jobs. The Windows
artifact 16314754668 (189690 bytes) includes the strict framed model
probe. Outer SHA-256:
4c13462cb00b8b8de435df151abcbc3951eb018abcf6ab949703b37791f126e0.
Retention until 2026-12-16T18:01:17Z; unsigned QA only. Synthetic provider
tests do not establish real inference.

The readiness panel now retains the latest model-test result with the
tested model tag and completed step count. It distinguishes incomplete,
wrong-answer, context-limit and successful outcomes. Reset/stop preserve
the latest result; a new session clears it. It is window-local and
does not persist prompts, answers or results. Existing model selection,
inference and protocol boundaries remain unchanged.

The mandatory Windows synthetic HTTP probe now opens the actual Tk
window from the checked-in GUI source using the real built CLI and the
exclusive loopback fixture. A trusted in-process test driver operates
the existing controls; it is not reachable via CLI flags or preferences.
The test exercises explicit inventory refresh, no automatic selection,
chosen model start, random-token three-turn test, exact ordered HTTP
history, draft preservation, reset, wrong first reply with no further
requests, stop, idle recovery and retained test result. The driver has
a 30-second decision deadline; existing session cleanup and CI job
timeouts still apply. This is a real widget integration test against
synthetic inference, not a real model run. The separate relocated
embedded-GUI fixture package smoke remains mandatory.

New Windows/Linux CI and packaging are NOT RUN/UNVERIFIED at authoring.
Real local inference still requires an independently configured trusted
Ollama and installed model. No download, alternative entry point,
dependency, release or merge.

## Verified Tk model workflow and observed response timing

CI 48378523208 at c5828ce passed all four required jobs. Windows job
148569896061 explicitly reported PASS for the real Tk inventory, model
selection, three-turn test and first-failure stop against the synthetic
HTTP fixture. Windows QA artifact 16323412611 (190000 bytes), outer
SHA-256 e33e350606ef12078757be4477f90439e040d5521fa51be853e66e9cf05dd2f0.
Retention until 2026-12-16T18:53:46Z. No real model inference.

The existing model test panel adds observed monotonic elapsed durations
for each completed reply (up to three samples) and their sum. Measurement
starts before enqueue and ends when the UI handles the reply; it includes
queue, IPC, HTTP, model processing and UI polling delay, not inference-only
speed or first-token latency. A wrong answer still records the completed
reply duration; an unanswered/error turn does not fabricate a sample.
Reset/stop preserve the latest result and measurements, and a new session
or new test clears them. Window-local only; no telemetry or saved prompts.

The existing packaged live-check script measures full framed CLI session
wall duration on PASS, including process setup and teardown but excluding
the separate version check. This differs from the GUI sum of completed
response durations. Neither metric is tokens/second, peak RAM/VRAM or a
general benchmark. No resource budget or performance threshold is inferred.
The existing required probe checks deterministic formatting, rejects invalid
sample inputs, checks positive observed CLI duration and tests the actual
Tk labels for three successful replies, one wrong reply, reset and stop
retention. New CI and real model performance remain unverified. No new
dependency, model download, runner configuration, production release or
merge. A real test requires a separately trusted local-only Ollama host
with a selected installed model.

## Goal runtime parity - first persistent draft slice

The previous chat-only Alpha is a diagnostic surface, not the product goal.
The target is a continuous, authority-safe task orchestration runtime. The
existing canonical nova10 executable and provider/GUI paths are preserved.
No private source, database, credential or deployment configuration is
included in this public repository; the implementation restores the
reviewed behavioral contracts with independent code.

The native runtime owns ten typed lifecycle states and their transition
shape, separate from admission and execution authority. The canonical CLI
now links nova10-runtime. The first durable slice deliberately allows only
CREATED revision-1 drafts. An operator chooses an existing trusted local
directory and trusted absolute Python executable. Python's standard-library
SQLite adapter owns persistence only; it receives a fixed host-selected
operation and bounded title, not arbitrary SQL or model proposals. The
native bridge validates returned IDs, state, revision, title and row count.
New databases use a dedicated filename, application ID, schema version,
WAL and synchronous FULL. Draft and creation event share one transaction.
Existing unrelated databases and linked/reparse paths are rejected.
This is a new draft schema, not a legacy database migration, a full goal
registry, or a qualified production trust boundary.

Example in PowerShell, using explicitly chosen absolute paths:

```powershell
$python = python -c "import sys; print(sys.executable)"
$directory = (Resolve-Path ./my-existing-goal-directory).Path
.\nova10.exe goals init --directory "$directory" --python "$python"
"Review test results" | .\nova10.exe goals create --directory "$directory" --python "$python"
.\nova10.exe goals list --directory "$directory" --python "$python"
```

The directory must already exist and be under the operator's exclusive
control. No automatic directory creation or existing database adoption.
List returns the latest 20 drafts, not a full paginated inventory.
A storage timeout after commit can be ambiguous; no automatic retry is
performed and the operator must inspect existing drafts before repeating.
Do not use an untrusted or concurrently modified directory; path checks
are not race-free hostile filesystem containment. The adapter can create
SQLite auxiliary files even on read-only access. Failed initialization
may leave a file that requires explicit inspection. No write to legacy
data, no automatic admission, no execution, no authority grant.

Required CI adds 100 lifecycle pair checks, native input/output rejection
and actual separate-process SQLite draft init/create/list, Unicode path,
atomic event, invalid input, unsupported operation and foreign database
preservation checks. New CI is unverified at authoring. The desktop goal
center, identity-bound admission, durable revision updates/checkpoints,
recovery, action ledger, worker/resource scheduler, model proposal plane,
plugin gateway and native distribution remain open. The new CLI subcommand
is part of the existing executable, not a second launcher. No new external
dependency, release or merge.
