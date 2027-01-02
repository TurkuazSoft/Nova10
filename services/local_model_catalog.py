# Dosya Yolu: REPO_ROOT/services/local_model_catalog.py
# Amac: Yetkili yerel model katalogu ve kesin indirme kimlikleri
# Modul - Python Service
# Version: 0.1.0
# Aciklama: 2026-12-28 resmi registry manifestlerinden dogrulandi
# Bagimli Oldugu Katman: Service | View

from dataclasses import dataclass


@dataclass(frozen=True)
class CatalogModel:
    id: str
    title: str
    family: str
    kind: str
    note: str
    size_bytes: int | None
    digest: str | None
    recommended: bool = False
    availability: str = "download"
    source_url: str | None = None
    license_url: str | None = None
    source_revision: str | None = None
    qualification: str | None = None

    def public(self):
        return {"id":self.id, "title":self.title, "family":self.family, "kind":self.kind,
                "note":self.note, "size_gb": round(self.size_bytes/1_000_000_000,2) if self.size_bytes else None,
                "size_bytes":self.size_bytes, "digest":self.digest, "recommended":self.recommended,
                "availability":self.availability, "source_url":self.source_url,
                "license_url":self.license_url, "source_revision":self.source_revision,
                "qualification":self.qualification}


# Exact registry.ollama.ai/v2/library/<model>/manifests/<tag> response hashes.
# No user-supplied URL, cloud tag, mutable latest alias or default pull.
CATALOG = (
    CatalogModel("smollm2:135m","SmolLM2 135M","Hugging Face","Bağlantı testi",
                 "Çok hafif deneme modeli; kalite için önerilmez.",270898672,
                 "9077fe9d2ae1a4a41a868836b56b8163731a8fe16621397028c2c76f838c6907"),
    CatalogModel("qwen3:1.7b","Qwen3 1.7B","Qwen","Sohbet",
                 "Düşük kaynakla hızlı yerel deneme.",1359293444,
                 "8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"),
    CatalogModel("qwen3:4b","Qwen3 4B","Qwen","Sohbet",
                 "Genel amaçlı çok dilli model; küçük bilgisayarlar için dengeli aday.",2497293931,
                 "359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7",True),
    CatalogModel("llama3.2:3b","Llama 3.2 3B","Meta","Sohbet",
                 "Kompakt metin modeli; genel sohbet ve özetleme.",2019393189,
                 "a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72"),
    CatalogModel("gemma3:4b","Gemma 3 4B","Google","Sohbet",
                 "Genel amaçlı çok dilli model; burada yalnızca metin sohbeti.",3350272403,
                 "68ceab7e468a31c988b44d5a4984a0e21f58c4f7158c6ce29c1804babac38df7"),
    CatalogModel("qwen2.5-coder:7b","Qwen2.5 Coder 7B","Qwen","Kodlama",
                 "Kodlama için daha büyük yerel model.",4683087561,
                 "dae161e27b0e90dd1856c8bb3209201fd6736d8eb66298e75ed87571486f4364",True),
    CatalogModel("qwen3:8b","Qwen3 8B","Qwen","Sohbet",
                 "Daha fazla disk ve bellek gerektiren genel amaçlı aday.",5225388164,
                 "500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41"),
    # 2026-12-29: exact local llama.cpp GGUF registry manifest (not MLX/cloud).
    # This is an optional chat candidate, not admission to the decision/Work engine.
    CatalogModel("nemotron-3-nano:4b","Nemotron 3 Nano 4B","NVIDIA","Sohbet / karar adayı",
                 "2,84 GB Q4_K_M. Yerel karar motoru adayı; otomatik etkinleştirilmez.",
                 2837597147,"d94b6dfae26d340fd16599d8cd5301945bb42b6bd7a7c70f2078559562f60cbe",
                 source_url="https://ollama.com/library/nemotron-3-nano:4b",
                 license_url="https://ollama.com/library/nemotron-3-nano:4b/blobs/355e036064fa",
                 qualification="Linux sohbet/Reason doğrulandı · karar motoru doğrulanmadı"),
    # 2026-12-29: official HF model cards are public but gated; never
    # treat their repository IDs as runnable or allow a direct pull.
    CatalogModel("BILGEM-AI/Bilge-9B-base","Bilge 9B Base","TÜBİTAK BİLGEM · Resmî","Metin tamamlama",
                 "Temel model; doğrudan sohbet için değil. Ağırlıklara erişim Hugging Face'in kendi koşullarına bağlı; doğrudan Ollama paketi yok.",
                 None,None,availability="gated",source_url="https://huggingface.co/BILGEM-AI/Bilge-9B-base",
                 license_url="https://bilge.gov.tr/license/",
                 source_revision="e7579703dd60b6ad3b97630560cc4840f7ba755b",qualification="Resmî kaynak · yerel çalışma doğrulanmadı"),
    CatalogModel("hf.co/merterbak/Kivilcim-Bilge-9B-Instruct-TR-GGUF:Q4_K_M",
                 "Kıvılcım Bilge 9B Instruct","Bilge tabanlı · Bağımsız topluluk","Türkçe sohbet",
                 "5,5 GB GGUF Q4_K_M. TÜBİTAK'ın resmî sohbet modeli değildir.",
                 5531069624,"06600bbc0db1eefb0211085617b72e3b66080feb55720ce375cc575820bea29c",
                 source_url="https://huggingface.co/merterbak/Kivilcim-Bilge-9B-Instruct-TR-GGUF",
                 license_url="https://bilge.gov.tr/license/",
                 source_revision="21a69a59855d967dc92580abfdb4516a1f202cc3",
                 qualification="Manifest doğrulandı · gerçek model testi bekliyor"),
    CatalogModel("BILGEM-AI/Bilge-gemma3-27b-translate","Bilge 27B Translate","TÜBİTAK BİLGEM · Resmî",
                 "Türkçe–İngilizce çeviri","Çeviriye özel model. Genel sohbet için değil; doğrudan Ollama paketi yok; model ve koşulları resmî kaynağında.",
                 None,None,availability="gated",
                 source_url="https://huggingface.co/BILGEM-AI/Bilge-gemma3-27b-translate",
                 license_url="https://bilge.gov.tr/license/",
                 source_revision="eeb5e232921a1a6c7e56f97a6e4d142fac020bd3",
                 qualification="Resmî kaynak · yerel çalışma doğrulanmadı"),
)
BY_ID = {item.id:item for item in CATALOG if item.availability=="download"}
