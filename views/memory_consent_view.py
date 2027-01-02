# Dosya Yolu: REPO_ROOT/views/memory_consent_view.py
# Amac: Web tabanli hafiza inceleme ve onay gorunumu
# Modul - Python View
# Version: 0.2.0
# Aciklama: Escape edilmis tam veri, script yok, iki asamali form
# Bagimli Oldugu Katman: Service | View

import html
import json
import unicodedata
from datetime import datetime

from services.project_memory_consent import MemoryConsentPreview
from services.project_memory_web_review import REVIEW_PATH, DECISION_PATH

def _printable_json(value):
    # Preserve exact string semantics, expose controls and invisible/bidi
    # characters as JSON escapes, and never allow native markup or mnemonics.
    raw = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    parts = []
    for char in raw:
        if (32 <= ord(char) < 127 and char not in '<>&') or (
                char.isprintable() and unicodedata.category(char).startswith('L')
                and unicodedata.name(char, '').startswith('LATIN ')):
            parts.append(char)
        else:
            parts.append(json.dumps(char, ensure_ascii=True)[1:-1]
                         if ord(char) > 127 else f'\\u{ord(char):04x}')
    return ''.join(parts)


def review_document(preview: MemoryConsentPreview) -> str:
    if not isinstance(preview, MemoryConsentPreview):
        raise ValueError('PROJECT_MEMORY_REVIEW_INVALID')
    candidate = preview.candidate
    return _printable_json({
        'project': candidate.project_id,
        'goal': candidate.goal_id,
        'request': candidate.request_id,
        'endpoint': preview.endpoint,
        'model': preview.model,
        'payload': preview.payload,
    })



# Semantic color values sourced from DevStandards v3.6.0 design/tokens/*.json.
THEME_COLORS = {
  "light": {
    "background": "#F8FAFC",
    "surface": "#FFFFFF",
    "surface-muted": "#F1F5F9",
    "text": "#0F172A",
    "text-muted": "#475569",
    "primary": "#0F766E",
    "on-primary": "#FFFFFF",
    "accent": "#0D9488",
    "border": "#64748B",
    "focus": "#115E59",
    "success": "#166534",
    "warning": "#92400E",
    "error": "#B91C1C",
    "info": "#1D4ED8"
  },
  "dark": {
    "background": "#0F172A",
    "surface": "#1E293B",
    "surface-muted": "#334155",
    "text": "#F8FAFC",
    "text-muted": "#CBD5E1",
    "primary": "#5EEAD4",
    "on-primary": "#042F2E",
    "accent": "#2DD4BF",
    "border": "#94A3B8",
    "focus": "#5EEAD4",
    "success": "#86EFAC",
    "warning": "#FDE68A",
    "error": "#FCA5A5",
    "info": "#93C5FD"
  },
  "turkuaz": {
    "background": "#E9FBF9",
    "surface": "#FFFFFF",
    "surface-muted": "#CCFBF1",
    "text": "#115E59",
    "text-muted": "#475569",
    "primary": "#0F766E",
    "on-primary": "#FFFFFF",
    "accent": "#0D9488",
    "border": "#0F766E",
    "focus": "#115E59",
    "success": "#166534",
    "warning": "#92400E",
    "error": "#B91C1C",
    "info": "#1D4ED8"
  }
}

THEMES = ('auto', 'system', 'light', 'dark', 'turkuaz')
THEME_LABELS = ('Otomatik (saat)', 'Sistem', 'Açık', 'Koyu', 'Turkuaz')


def normalize_theme(theme):
    return theme if theme in THEMES else 'auto'


def _css(theme):
    theme = normalize_theme(theme)
    selected = ('light' if 7 <= datetime.now().hour < 19 else 'dark') if theme == 'auto' else theme
    def variables(name):
        return ';'.join(f'--{key}:{value}' for key, value in THEME_COLORS[name].items())
    base = f':root{{{variables("light" if selected == "system" else selected)}}}'
    if selected == 'system':
        base += f'@media(prefers-color-scheme:dark){{:root{{{variables("dark")}}}}}'
    return base + '''
*{box-sizing:border-box}body{margin:0;background:var(--background);color:var(--text);font:16px/1.55 system-ui,sans-serif}
main{max-width:940px;margin:0 auto;padding:clamp(16px,4vw,48px)}header{font-size:15px;font-weight:700;letter-spacing:.06em;margin-bottom:28px}
section{padding:clamp(16px,3vw,30px);background:var(--surface);border:1px solid var(--border);border-radius:12px}
h1{font-size:clamp(24px,4vw,32px);line-height:1.2;margin:0 0 16px}p{margin:0 0 20px}
label{display:block;font-weight:600;margin:16px 0 8px}input:not([type=checkbox]),select{width:100%;font:inherit;color:var(--text);background:var(--surface);border:1px solid var(--border);border-radius:6px;padding:12px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.65 ui-monospace,monospace;background:var(--surface-muted);padding:16px;border-radius:6px;border:1px solid var(--border)}
.actions{display:flex;flex-wrap:wrap;gap:12px;justify-content:flex-end;margin-top:24px}button{font:inherit;font-weight:700;min-height:44px;padding:10px 18px;border-radius:6px;border:1px solid var(--border);background:var(--surface);color:var(--text);cursor:pointer}
.primary{background:var(--primary);color:var(--on-primary);border-color:var(--primary)}:focus-visible{outline:3px solid var(--focus);outline-offset:3px}
.note{color:var(--text-muted)}.warning{color:var(--warning);font-weight:600}a{color:var(--text)}
@media(forced-colors:active){button,input,select,pre,section{border:1px solid ButtonText}}
'''


def _page(title, content, theme='auto'):
    return ('<!doctype html><html lang="tr"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{html.escape(title)} — NOVA10</title><style>{_css(theme)}</style>'
            '</head><body><main><header>NOVA10 / Hafıza</header>'
            f'<section><h1>{html.escape(title)}</h1>{content}</section></main></body></html>').encode('utf-8')


def landing(theme='auto'):
    theme = normalize_theme(theme)
    options = ''.join(f'<option value="{t}"{" selected" if t == theme else ""}>{label}</option>'
                      for t, label in zip(THEMES, THEME_LABELS))
    return _page('Hafıza paylaşımı', f'''
<p>Yerel NOVA10 uygulamasının verdiği tek kullanımlık kodu girin. Kod olmadan hafıza içeriği gösterilmez.</p>
<form method="post" action="{REVIEW_PATH}" autocomplete="off">
<label for="code">Eşleştirme kodu</label><input id="code" name="code" type="password" maxlength="43" required autocomplete="off" spellcheck="false">
<label for="theme">Görünüm</label><select id="theme" name="theme">{options}</select>
<div class="actions"><button class="primary" type="submit">İçeriği incele</button></div></form>''', theme)


def preview_page(preview, ticket, theme='auto'):
    return _page('Gönderilecek hafızayı inceleyin', f'''
<p>Model hedefi ve aktarılacak içeriğin tamamı aşağıdadır. JSON kaçışları görünmeyen karakterleri güvenli biçimde gösterir.</p>
<pre aria-label="Gönderilecek tam veri">{html.escape(review_document(preview))}</pre>
<p class="warning">Gönderilen veri geri alınamaz. Onay yalnızca bu istek için geçerlidir.</p>
<form method="post" action="{DECISION_PATH}" autocomplete="off">
<input type="hidden" name="ticket" value="{html.escape(ticket, quote=True)}">
<label><input type="checkbox" name="confirm" value="yes" required> İçeriği inceledim ve bu model hedefine paylaşılmasını onaylıyorum.</label>
<div class="actions"><button type="submit" name="decision" value="reject" formnovalidate>Reddet</button>
<button class="primary" type="submit" name="decision" value="approve">Bu isteği onayla</button></div></form>''', theme)


def decision_page(approved, theme='auto'):
    message = ('Onayınız alındı. Aktarım ayrıca güvenlik ve native yetki denetiminden geçecek.'
               if approved else 'Paylaşım reddedildi.')
    return _page('Onay alındı' if approved else 'İstek reddedildi', f'<p>{message}</p>', theme)


def denied_page(theme='auto'):
    return _page('İstek kullanılamıyor', '<p>Kod geçersiz, süresi dolmuş veya işlem tamamlanmış olabilir.</p>'
                 f'<a href="{REVIEW_PATH}">Hafıza paylaşımına dön</a>', theme)
