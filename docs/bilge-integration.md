<!--
Dosya Yolu: REPO_ROOT/docs/bilge-integration.md
Amac: BILGE Turkce uzman model entegrasyonu karar taslagi
Modul - Markdown
Version: 0.1.0
Aciklama: Opsiyonel yerel model adaptoru, kabul ve guvenlik kapilari
Bagimli Oldugu Katman: Documentation
-->
# BILGE Turkish language specialist — proposed

Date: 2026-12-08. Status: PLAN ONLY. Foundation PR #1 remains independent.

- GOAL: Add one optional Turkish language specialist without replacing the default model.
- CANONICAL_ENTRYPOINT: Existing nova10 CLI; no new CLI or launcher.
- DELIVERABLE: Qualified local model through the future common Python model provider contract.
- REPO_BRANCH: feat/bilge-integration, based on Foundation commit b372529580434be5199f2242612e5d951dca1c91.
- IN_SCOPE: Provider registration, manual selection, Turkish evaluation, optional routing after qualification, documentation and focused tests.
- NON_GOALS: Fine-tuning, multiple BILGE models, production execution, changes to Foundation security boundaries, release.
- BLOCKERS: Foundation excludes production model calls; authenticated transport, sandbox and provider contract are not yet qualified. Model distribution, exact license, artifact identity, runtime compatibility and hardware requirements need verification. Base CI 47995815285 failed; no passing status inferred.

## Proposed design

Candidate: BILGE 27B instruction-tuned model (exact upstream identifier pending verification). Evaluate the officially supported local backend first; llama.cpp, Ollama and Transformers are candidates, not dependencies. Select one supported backend. Do not bundle weights in source or install by default.

Python owns model inference and proposals. Rust owns IPC, OS identity, sandbox, capabilities and execution admission as specified in [architecture.md](architecture.md). Model output is untrusted text. No tool, shell, filesystem or network authority is derived from inference. Default deny. No silent cloud fallback; user privacy policy applies to all routing. Store weights under configured trusted storage, pin upstream revision and verify integrity; do not execute unreviewed remote model code.

## Qualification and acceptance

1. Finish required Foundation and provider boundaries; no bypass of [foundation.md](foundation.md).
2. Verify official license and attribution, weight provenance, revision, backend support and resource limits.
3. Implement one opt-in adapter with disabled-by-default registration, manual selection, bounded requests, cancellation, timeout and typed errors; preserve existing default when disabled.
4. Compare against the default model with a fixed 500-example Turkish set: understanding 100, natural language 100, idioms 75, translation 75, technical Turkish 50, context 50, safety 50. Use blinded paired evaluation, report accuracy and language quality, meaning preservation, latency and peak RAM/VRAM. Define thresholds before evaluation; automatic routing only if evidence supports it.
5. Test unavailable model, malformed output, timeout, resource exhaustion, disabled provider, denied execution, no unauthorized data transfer and unchanged default path. Run focused contract tests and Windows/Linux real-model smoke on suitable hardware. Keep model downloads out of default CI.
6. Review and document license obligations and actual supported configuration; integrate only with approved PR after required tests pass.

PLAN: recorded. IMPLEMENTATION, BUILD, UNIT, INTEGRATION, MODEL_RUNTIME: NOT RUN. No release or merge authorized.
