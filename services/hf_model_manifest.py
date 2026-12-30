# Dosya Yolu: REPO_ROOT/services/hf_model_manifest.py
# Amac: Sabit resmi HF model dosya kimligi ve boyut envanteri
# Modul - Python Service
# Version: 0.1.0
# Aciklama: 2026-12-30 public HF API revision metadata; gated bytes NOT_RUN
# Bagimli Oldugu Katman: Model Provider
from dataclasses import dataclass

@dataclass(frozen=True)
class SnapshotFile:
    name: str
    bytes: int
    digest_type: str
    digest: str

@dataclass(frozen=True)
class Snapshot:
    repo: str
    revision: str
    files: tuple[SnapshotFile, ...]

    @property
    def size_bytes(self):
        return sum(file.bytes for file in self.files)

    @property
    def probe(self):
        return next(file for file in self.files if file.name.endswith(".safetensors"))

SNAPSHOTS = (
    Snapshot('BILGEM-AI/Bilge-9B-base', 'e7579703dd60b6ad3b97630560cc4840f7ba755b', (
        SnapshotFile('LICENSE', 21631, 'git-blob-sha1', '34fad24d0412e8607c1cd64448adab9bdf563735'),
        SnapshotFile('NOTICE', 390, 'git-blob-sha1', 'bd5da011b36738778bfe936313b1e73de3c2470e'),
        SnapshotFile('README.md', 6702, 'git-blob-sha1', '2de335c2015475f8cf614d65c7d52bcf7dd16959'),
        SnapshotFile('TRADEMARK.md', 5644, 'git-blob-sha1', '15de08566d4d08e1d69b33bd0a109cd37567c525'),
        SnapshotFile('config.json', 1581, 'git-blob-sha1', '2683365f6879012c63b3f400d3b6857e7f23601c'),
        SnapshotFile('generation_config.json', 250, 'git-blob-sha1', '173addf76832108741a79885a4b6d5095a0071b5'),
        SnapshotFile('model.safetensors', 18063433152, 'sha256', '4143d31e17dd054485e0aa7d2dec4330168f7fce80be8994991269617fa7ea12'),
        SnapshotFile('tokenizer.json', 10857340, 'sha256', 'a4dec2a3a50d29eadfda1e2a9ccf2d346dc91064045b0658662e97b4cd106ef1'),
        SnapshotFile('tokenizer_config.json', 334, 'git-blob-sha1', '075d3c731d0da349d8126398118cb6a42355dc74'),
    )),
    Snapshot('BILGEM-AI/Bilge-gemma3-27b-translate', 'eeb5e232921a1a6c7e56f97a6e4d142fac020bd3', (
        SnapshotFile('BILGE_ADDITIONAL_TERMS.txt', 18213, 'git-blob-sha1', 'c8a04f10e4cdb5bd1c5679513ccdf13f94b89619'),
        SnapshotFile('LICENSE', 10541, 'git-blob-sha1', 'd483de1f58e5de355d8d184f6a7bf42f05875b63'),
        SnapshotFile('NOTICE', 730, 'git-blob-sha1', '687b662500bd275601dab4cb8b588566475adf8a'),
        SnapshotFile('README.md', 8281, 'git-blob-sha1', 'ea38bd5999b3c13c47d067f31f3e4e10127f9fe8'),
        SnapshotFile('TRADEMARK.md', 5644, 'git-blob-sha1', '15de08566d4d08e1d69b33bd0a109cd37567c525'),
        SnapshotFile('added_tokens.json', 35, 'git-blob-sha1', 'e17bde03d42feda32d1abfca6d3b598b9a020df7'),
        SnapshotFile('chat_template.jinja', 1532, 'git-blob-sha1', '1117055ab8e8c90e1b200be00cddb78943616d9e'),
        SnapshotFile('config.json', 971, 'git-blob-sha1', 'c1c0faa2ef4cf48a6246f8ced78353adbf692905'),
        SnapshotFile('generation_config.json', 230, 'git-blob-sha1', '03715b22c760d06aa33e3660029f5b477a54f4a3'),
        SnapshotFile('model-00001-of-00012.safetensors', 4933291368, 'sha256', '93bac08f0fb53fe781eba750dcd05e20adf22bd711a901442fb7050708114717'),
        SnapshotFile('model-00002-of-00012.safetensors', 4954792944, 'sha256', '5cd88c65caf50b701944e9fe0f7883404242c97681ae5456273861e3a25f4d09'),
        SnapshotFile('model-00003-of-00012.safetensors', 4954792984, 'sha256', 'c9f025b575814e6a26ebfb6ccce3b2fae31ef4457b223edb0c6f534b5d62d3ab'),
        SnapshotFile('model-00004-of-00012.safetensors', 4954793016, 'sha256', '2478ffaa83c1f79fd6f6f5dbfc3c021da14eba0d257631c77ac238a02d089d56'),
        SnapshotFile('model-00005-of-00012.safetensors', 4954793016, 'sha256', '2b2b73be7268852262ee70045fda9055b9a9cbbd8297d5d4a8e25397df6396e4'),
        SnapshotFile('model-00006-of-00012.safetensors', 4954793016, 'sha256', 'd563ea29d8b85358f285c37c6a9a06fd4dc5ee6284c5ba85c3f19c4656d2e195'),
        SnapshotFile('model-00007-of-00012.safetensors', 4954793016, 'sha256', '8ca68a3488176a443d17a31eaaf4664455f0bc34f21a3b0a09488ff2237bfb3e'),
        SnapshotFile('model-00008-of-00012.safetensors', 4954793016, 'sha256', 'e4f070bcf40c85749b9ec6e5680d80f0846ef79ad8f83e87df914178a725c097'),
        SnapshotFile('model-00009-of-00012.safetensors', 4954793016, 'sha256', '76d87febd32a996067685f81ee01102037812e4241dd268e1080f435359c0abd'),
        SnapshotFile('model-00010-of-00012.safetensors', 4954793016, 'sha256', '6f962f0b595b559559164f22a5801739d7eab35b5b0baff499f766ec9be63f01'),
        SnapshotFile('model-00011-of-00012.safetensors', 4997942528, 'sha256', '0e437474a6e9848c9e983d16def8c0f7121cd471f2c2b5bd889290c9609edabe'),
        SnapshotFile('model-00012-of-00012.safetensors', 340609032, 'sha256', 'c489772301ab06efff00e6213fc42bf4705c3df0a530bc416e5db096a9729c97'),
        SnapshotFile('model.safetensors.index.json', 126688, 'git-blob-sha1', '9b5e8e1e44a79e06d8e05fc5f8af380cfa495434'),
        SnapshotFile('preprocessor_config.json', 570, 'git-blob-sha1', 'b1e00fc184f61b698181821169c6374cd5813e5c'),
        SnapshotFile('processor_config.json', 70, 'git-blob-sha1', '453c7966d4b5d0b4a317c585989f64c58c2a6bf0'),
        SnapshotFile('prohibited_use_policy.md', 3880, 'git-blob-sha1', '29da230fe15125066cceb507b0c16e812bc62c22'),
        SnapshotFile('special_tokens_map.json', 670, 'git-blob-sha1', 'bdd437b84a1eacd8b8da6a335bb31993e5502259'),
        SnapshotFile('tokenizer.json', 33384568, 'sha256', '4667f2089529e8e7657cfb6d1c19910ae71ff5f28aa7ab2ff2763330affad795'),
        SnapshotFile('tokenizer_config.json', 1157067, 'git-blob-sha1', '22e3a07186dd07aa29a56022fcd7482bcfa3dafd'),
    )),
)
BY_REPO = {item.repo: item for item in SNAPSHOTS}
