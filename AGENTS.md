<!--
Dosya Yolu: REPO_ROOT/AGENTS.md
Amac: Proje gelistirme sozlesmesi
Modul - Markdown
Version: 0.1.0
Aciklama: Proje gelistirme sozlesmesi
Bagimli Oldugu Katman: Documentation
-->
# NOVA10 Agent Contract

BURAK DEV STANDARD v3.1.0 uygulanir. Yetkili gelistirici merkezi kaynagi commit 4de0db5ab25a59c06e841958aae1ecb136bb2577 uzerinden okumali; erisim yoksa acikca raporlamali. Rust profili, scope, security, testing, portable paths ve git workflow baglayicidir.

- Tek kanonik CLI: nova10.
- Rust enforcement; Python proposals only. Default deny.
- Public repo: private kaynaklar, kimlik bilgileri ve ic ortam ayrintilari yasak.
- Anlamli paketler; CI PENDING taslak ilerlemeyi engellemez. Main merge/release ayri onay ister.
- [Foundation kontrati](docs/foundation.md) ve [mimari karar](docs/architecture.md) takip edilir.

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
