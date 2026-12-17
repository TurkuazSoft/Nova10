<!--
Dosya Yolu: REPO_ROOT/scripts/AGENTS.md
Amac: BILGE gelistirme ve test kapsam kurallarini korur
Modul - Markdown
Version: 0.1.0
Aciklama: Ust AGENTS kontratina ek yerel BILGE kapsam sinirlari
Bagimli Oldugu Katman: Documentation | Test
-->
# BILGE development scope

Inherit the repository root AGENTS.md. These constraints apply to BILGE
development scripts and related tests; the approved product entrypoint
and default-deny authority remain unchanged.

## BILGE branch scope (2026-12-17)

- Existing feat/bilge-integration / PR #2: Turkish tokenizer qualification
  first, optional local embedding retrieval second, instruction inference
  deferred. Keep model-native token IDs and budgets separate.
- Nemotron remains primary planner on feat/nova9-revision / PR #4.
  Preserve canonical nova10 CLI, Rust authority and independent AURA.
- No gated artifact download or redistribution before authorized license
  acceptance, pinned provenance and backend review. No automatic
  activation, remote code or silent network fallback.
- Follow docs/bilge-integration.md role revision; no branch merge/release.
