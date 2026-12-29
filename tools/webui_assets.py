# Dosya Yolu: REPO_ROOT/tools/webui_assets.py
# Amac: Guvenilir build kokunden sinirli statik WebUI asset'lerini yuklemek
# Modul - Python Tool
# Version: 0.1.0
# Aciklama: Request path dosya sistemine iletilmez; exact in-memory allowlist
# Bagimli Oldugu Katman: Tool

import re
from pathlib import Path

MAX_ASSET_BYTES = 4 * 1024 * 1024
_ASSET = re.compile(r'/(assets/index-[A-Za-z0-9_-]{1,80}\.(?:js|css))')


def load_webui_assets(root: Path):
    if not root.is_absolute() or root.resolve() != root:
        raise ValueError('WEBUI_BUILD_ROOT_INVALID')

    def read(path):
        if path.resolve() != path or not path.is_file():
            raise ValueError('WEBUI_BUILD_INVALID')
        with path.open('rb') as stream:
            data = stream.read(MAX_ASSET_BYTES + 1)
        if not data or len(data) > MAX_ASSET_BYTES:
            raise ValueError('WEBUI_BUILD_INVALID')
        return data

    index = read(root / 'index.html')
    refs = set(_ASSET.findall(index.decode('utf-8')))
    if len(refs) != 2 or {Path(ref).suffix for ref in refs} != {'.js', '.css'}:
        raise ValueError('WEBUI_BUILD_INVALID')
    assets = {'/': ('text/html; charset=utf-8', index)}
    if b'href="/assets/nova10.svg"' in index:
        logo = read(root / "assets/nova10.svg")
        if len(logo) > 65536 or not logo.startswith(b"<svg"):
            raise ValueError('WEBUI_BRAND_ASSET_INVALID')
        assets["/assets/nova10.svg"] = ("image/svg+xml", logo)
    for ref in refs:
        content_type = 'text/javascript; charset=utf-8' if ref.endswith('.js') else 'text/css; charset=utf-8'
        assets['/' + ref] = (content_type, read(root / ref))
    return assets
