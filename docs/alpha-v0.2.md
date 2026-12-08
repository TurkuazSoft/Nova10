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

The first slice is a deterministic offline CLI fixture and boundary tests. The next slice adds real inference; do not describe the fixture as a chatbot model.
