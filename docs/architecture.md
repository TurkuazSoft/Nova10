<!--
Dosya Yolu: REPO_ROOT/docs/architecture.md
Amac: Native mimari taslagi
Modul - Markdown
Version: 0.1.0
Aciklama: Native mimari taslagi
Bagimli Oldugu Katman: Documentation
-->
# ADR-001 — Native runtime boundary

Status: proposed, 2026-12-06.

Rust owns process identity, capability enforcement, IPC, sandbox, secret access and durable side-effect admission. Python owns model inference adapters and planning; proposals confer no execution authority. C/C++ interoperability may be evaluated through narrowly scoped FFI. Windows and Linux are first-class targets. No big-bang migration; preserve semantic behavior via independently reviewed conformance tests.

## IPC v1 proposal (framing implemented; envelope pending)

Length-prefixed bounded frames, maximum 65536 bytes, big-endian u32 length. Semantic envelope fields: protocol_version, request_id, message_kind, payload. Session identity must be bound to OS process identity and an authenticated handshake; a PID or payload field alone is not proof. Reject unsupported versions, duplicate request IDs within session, invalid UTF-8, invalid schema and oversized frames before dispatch. HELLO, heartbeat, request, result and error are proposed kinds. The in-memory frame codec validates nonempty UTF-8 bodies and exact frame length; semantic validation, transport, timeouts and authentication remain unimplemented. Never dispatch solely on successful frame decoding.

## Threat boundaries

Untrusted model output and worker messages are data. No arbitrary shell, no inherited secrets, no ambient filesystem or network access. Unsupported sandbox capabilities fail closed. Intent must be durable before side effects; recovery must reconcile rather than blindly replay. No direct mutation of legacy databases: explicit backup, dry run and migration validation first.

## Ownership and sequencing

Current crates: nova10-core (types/errors), nova10-cli (read-only entrypoint), nova10-ipc (bounded in-memory framing). Future slices: process/IPC; sandbox/secrets; resource and package provenance; control plane; Python bridge; plugins; dual-run parity. UI and database choices remain provisional. Native plugin ABI must be versioned; out-of-process isolation preferred.

## Alternatives

Full rewrite rejected due to compatibility risk. All-Python runtime retained as behavioral reference, not default future enforcement architecture.
