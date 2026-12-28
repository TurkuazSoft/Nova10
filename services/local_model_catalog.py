# Dosya Yolu: REPO_ROOT/services/local_model_catalog.py
# Amac: Yetkili Ollama resmi model katalogu ve kesin indirme kimlikleri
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
    size_bytes: int
    digest: str
    recommended: bool = False

    def public(self):
        return {"id":self.id, "title":self.title, "family":self.family, "kind":self.kind,
                "note":self.note, "size_gb": round(self.size_bytes/1_000_000_000,2),
                "size_bytes":self.size_bytes, "digest":self.digest, "recommended":self.recommended}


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
)
BY_ID = {item.id:item for item in CATALOG}
