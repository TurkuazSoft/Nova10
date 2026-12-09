# Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/gui.py
# Amac: Kanonik Nova10 sohbet motoru icin masaustu sunum katmani
# Modul - Python
# Version: 0.1.0
# Aciklama: Trusted Tk client; bounded framed text; no independent inference
# Bagimli Oldugu Katman: Presentation | CLI

import os
import queue
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import threading
import unicodedata
from pathlib import Path

HEADER = b"NOVA10-UI/1\n"
MAX_PROMPT = 4096
MAX_REPLY = 16385
POLL_MS = 50
MAX_INVENTORY_BYTES = 16_512
MAX_MODELS = 120
CHAT_PALETTES = {
    "Koyu": ("#17283b", "#eff6ff", "#77d9cc", "#e9f5ff"),
    "Açık": ("#f6f8fa", "#192b3a", "#146c64", "#24394d"),
}
CHAT_FONT_SIZES = (11, 13, 15, 17)
PREFERENCES_HEADER = "NOVA10-APPEARANCE/1"
MAX_PREFERENCES_BYTES = 128
DEFAULT_APPEARANCE = ("Koyu", 11)
INVENTORY_TIMEOUT = 140
INVENTORY_OK = "Ollama: bağlantı başarılı."
INVENTORY_EMPTY = "Desteklenen model etiketi bulunamadı."
LIVE_QUESTION = "Türkiye’nin başkenti hangi şehirdir? Sadece şehir adını yaz."
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}:[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


def exact(stream, count):
    data = bytearray()
    while len(data) < count:
        part = stream.read(count - len(data))
        if not part:
            raise ValueError("truncated response")
        data.extend(part)
    return bytes(data)


def receive(stream):
    size = int.from_bytes(exact(stream, 4), "big")
    if not 1 <= size <= MAX_REPLY:
        raise ValueError("invalid response size")
    body = exact(stream, size)
    return body[0], body[1:].decode("utf-8")


def send(stream, kind, text):
    body = bytes([kind]) + text.encode("utf-8")
    if len(body) > MAX_PROMPT + 1:
        raise ValueError("oversized prompt")
    stream.write(len(body).to_bytes(4, "big") + body)
    stream.flush()


# @dev-id NOVA10-GUI-001
# @purpose Kanonik CLI oturumunu tek worker uzerinden yonetir.
# @reason Tk event loop ve model yanitlari birbirini bloklamamali.
# @contract Fixed child executable; one outstanding request; no active cancellation.
def session(binary, python, version, provider, model, commands, events):
    child = None
    outcome = ("failed", "Oturum başlatılamadı veya bağlantı kesildi.")
    try:
        args = [binary, "chat", "--interactive", "--framed", "--provider", provider]
        if provider == "ollama":
            args.extend(["--model", model, "--python", python])
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        child = subprocess.Popen(
            args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, creationflags=flags,
        )
        if exact(child.stdout, len(HEADER)) != HEADER:
            raise ValueError("protocol header")
        if receive(child.stdout) != (5, version + "\n" + provider):
            raise ValueError("session identity")
        events.put(("ready", ""))
        while True:
            kind, prompt = commands.get()
            send(child.stdin, kind, prompt)
            response, text = receive(child.stdout)
            if kind == 1 and response == 1:
                if not text.strip():
                    raise ValueError("empty reply")
                events.put(("reply", text))
            elif kind == 1 and response == 4 and text == "CONTEXT_LIMIT":
                events.put(("context", "Sohbet sınırı doldu. Yeni sohbet başlatın."))
            elif kind == 2 and (response, text) == (2, ""):
                events.put(("reset", ""))
            elif kind == 3 and (response, text) == (3, ""):
                outcome = ("closed", "")
                break
            else:
                raise ValueError("unexpected response")
    except (OSError, ValueError, UnicodeError):
        pass
    finally:
        if child is not None:
            try:
                child.stdin.close()
            except OSError:
                pass
            try:
                code = child.wait(timeout=130)
                if outcome[0] == "closed" and code != 0:
                    outcome = ("failed", "Oturum düzgün kapatılamadı.")
            except subprocess.TimeoutExpired:
                outcome = ("failed", "Oturum zaman aşımı; tam temizlik doğrulanmadı.")
                try:
                    child.kill()
                    child.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            except OSError:
                outcome = ("failed", "Oturum kapatma doğrulanamadı.")
            finally:
                try:
                    child.stdout.close()
                except OSError:
                    outcome = ("failed", "Oturum kapatma doğrulanamadı.")
        events.put(outcome)


def parse_inventory(raw):
    if not raw or len(raw) > MAX_INVENTORY_BYTES:
        raise ValueError("invalid inventory size")
    text = raw.decode("utf-8").replace("\r\n", "\n")
    if not text.endswith("\n"):
        raise ValueError("incomplete inventory")
    lines = text[:-1].split("\n")
    if lines[0] != INVENTORY_OK:
        raise ValueError("invalid inventory header")
    tags = lines[1:]
    if tags == [INVENTORY_EMPTY]:
        return ()
    if not 1 <= len(tags) <= MAX_MODELS or tags != sorted(set(tags)):
        raise ValueError("invalid inventory order or count")
    if any(not MODEL.fullmatch(tag) or "cloud" in tag.lower() for tag in tags):
        raise ValueError("invalid inventory tag")
    return tuple(tags)


# @dev-id NOVA10-GUI-003
# @purpose Model listesini kanonik salt okunur CLI komutundan alir.
# @reason GUI ayri bir network adaptorune veya inference yoluna sahip olmamali.
# @contract Only explicit refresh; no auto-selection, download or retry.
def inventory(binary, python, events):
    try:
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        result = subprocess.run(
            [binary, "models", "--provider", "ollama", "--python", python],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, creationflags=flags,
            timeout=INVENTORY_TIMEOUT, check=False,
        )
        if result.returncode != 0:
            raise ValueError("inventory command failed")
        events.put(("inventory", parse_inventory(result.stdout)))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        events.put(("inventory_failed", "Model listesi alınamadı. Ollama bağlantısını kontrol edin."))


def live_answer_ok(text):
    return bool(re.fullmatch(r"ankara[.!]?", text.strip().casefold()))


# @dev-id NOVA10-GUI-004
# @purpose Uc adimli kullanici baslatmali Turkce yanit ve hafiza smoke testi.
# @reason Tek dogru cevap sohbet baglaminin korundugunu kanitlamaz.
# @contract Fresh session only; synthetic token; no retry or fallback.
class ModelSmoke:
    def __init__(self, token):
        if not re.fullmatch(r"NOVA[0-9A-F]{8}", token):
            raise ValueError("invalid test token")
        self.token = token
        self.stage = 0
        self.prompts = (
            LIVE_QUESTION,
            f"Bu oturumdaki doğrulama kodum {token}. Sadece TAMAM yaz.",
            "Doğrulama kodum neydi? Yalnızca kodu yaz.",
        )

    def advance(self, text):
        if not 0 <= self.stage < len(self.prompts):
            raise ValueError("test already finished")
        if self.stage == 0:
            valid = live_answer_ok(text)
        elif self.stage == 1:
            valid = text.strip().casefold() == "tamam"
        else:
            valid = text.strip() == self.token
        if not valid:
            self.stage = -1
            return "fail", None
        self.stage += 1
        if self.stage == len(self.prompts):
            return "pass", None
        return "next", self.prompts[self.stage]


def encode_preferences(palette, size):
    if palette not in CHAT_PALETTES or type(size) is not int or size not in CHAT_FONT_SIZES:
        raise ValueError("unsupported appearance")
    theme = "dark" if palette == "Koyu" else "light"
    return f"{PREFERENCES_HEADER}\ntheme={theme}\nfont={size}\n".encode("ascii")


def parse_preferences(raw):
    if len(raw) > MAX_PREFERENCES_BYTES:
        raise ValueError("oversized appearance")
    text = raw.decode("ascii").replace("\r\n", "\n")
    lines = text.split("\n")
    if len(lines) != 4 or lines[0] != PREFERENCES_HEADER or lines[3]:
        raise ValueError("invalid appearance format")
    palettes = {"theme=dark": "Koyu", "theme=light": "Açık"}
    sizes = {f"font={size}": size for size in CHAT_FONT_SIZES}
    if lines[1] not in palettes or lines[2] not in sizes:
        raise ValueError("invalid appearance values")
    return palettes[lines[1]], sizes[lines[2]]


def reparse(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & 0x400
    )


# @dev-id NOVA10-GUI-005
# @purpose Explicit trusted local appearance-file path validation.
# @reason No implicit installation directory writes or link traversal.
# @contract Best-effort metadata checks; not race-free hostile-directory protection.
def preference_path(path, allow_new=False):
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts or path.suffix.lower() != ".conf":
        raise ValueError("invalid appearance path")
    if sys.platform == "win32" and (
        len(path.drive) != 2 or path.drive[1] != ":" or ":" in path.name
    ):
        raise ValueError("local drive required")
    for parent in path.parents:
        info = parent.lstat()
        if reparse(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("invalid appearance directory")
    try:
        info = path.lstat()
    except FileNotFoundError:
        if allow_new:
            return path
        raise
    if reparse(info) or not stat.S_ISREG(info.st_mode):
        raise ValueError("invalid appearance file")
    return path


def load_preferences(path):
    path = preference_path(path)
    with path.open("rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("invalid appearance file")
        return parse_preferences(stream.read(MAX_PREFERENCES_BYTES + 1))


# @dev-id NOVA10-GUI-006
# @purpose Explicitly save appearance data atomically in the selected directory.
# @reason Preserve the old settings on failed writes; never save model or chat data.
# @contract Trusted directory; replace only a validated appearance file.
def save_preferences(path, palette, size):
    data = encode_preferences(palette, size)
    path = preference_path(path, allow_new=True)
    if path.exists():
        load_preferences(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".nova10-",
                                         suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if path.exists():
            load_preferences(path)
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def runtime_supported(version):
    return tuple(version[:2]) >= (3, 10)


def inventory_status(kind, value=()):
    if kind == "pending":
        return "Ollama: kontrol ediliyor…"
    if kind == "inventory":
        return (f"Ollama: erişilebilir | {len(value)} uyumlu model"
                if value else "Ollama: erişilebilir | uyumlu model yok")
    if kind == "inventory_failed":
        return "Ollama: liste alınamadı | yerel sunucuyu kontrol edin"
    return "Ollama: henüz kontrol edilmedi"


def launch(binary, python, version, smoke=False, preferences=None):
    if not runtime_supported(sys.version_info):
        return 3
    try:
        import tkinter as tk
        from tkinter import filedialog, ttk
    except (ImportError, OSError):
        return 4

    initial_appearance = DEFAULT_APPEARANCE
    startup_error = False
    if preferences is not None:
        try:
            initial_appearance = load_preferences(preferences)
        except (OSError, ValueError):
            startup_error = True

    try:
        root = tk.Tk()
    except tk.TclError:
        return 4
    root.title("NOVA10 v" + version + " | Alpha")
    root.geometry("900x640")
    root.minsize(900, 580)
    root.configure(bg="#101b2b")

    title = tk.Label(root, text="NOVA10  v" + version + "  |  Alpha",
                     bg="#101b2b", fg="#e9f5ff", font=("Segoe UI", 19, "bold"))
    title.pack(anchor="w", padx=24, pady=(18, 8))
    readiness = ttk.LabelFrame(root, text="Başlangıç ve bağlantı", padding=(10, 5))
    readiness.pack(fill="x", padx=16, pady=(0, 4))
    python_version = ".".join(str(part) for part in sys.version_info[:3])
    tk_version = str(root.tk.call("package", "provide", "Tk"))
    runtime_label = ttk.Label(readiness, text=f"Python {python_version} | Tk {tk_version} | Hazır")
    runtime_label.pack(anchor="w")
    connection = tk.StringVar(value=inventory_status("unchecked"))
    ttk.Label(readiness, textvariable=connection).pack(anchor="w")
    ttk.Label(readiness, text="Deneme: Fixture  •  Gerçek AI: yerel Ollama ve kurulu model gerekir.",
              wraplength=820).pack(anchor="w")
    bar = ttk.Frame(root, padding=12)
    bar.pack(fill="x", padx=16)
    provider = tk.StringVar(value="")
    model = tk.StringVar(value="")
    choice = ttk.Combobox(bar, values=("fixture", "ollama"), textvariable=provider,
                          state="readonly", width=12)
    choice.pack(side="left", padx=4)
    model_entry = ttk.Combobox(bar, textvariable=model, width=24)
    model_entry.pack(side="left", padx=4)
    session_label = tk.StringVar(value="Aktif oturum yok")
    tk.Label(root, textvariable=session_label, bg="#101b2b", fg="#77d9cc",
             font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=24, pady=(6, 0))
    status = tk.StringVar(value="Görünüm dosyası okunamadı; varsayılan görünüm kullanılıyor."
                          if startup_error else "Sağlayıcı seçin. Fixture gerçek AI değildir.")
    ttk.Label(root, textvariable=status, foreground="#a9cedc",
              background="#101b2b").pack(anchor="w", padx=24, pady=8)

    appearance = ttk.Frame(root, padding=(8, 2))
    appearance.pack(fill="x", padx=16)
    ttk.Label(appearance, text="Sohbet görünümü").pack(side="left", padx=4)
    palette = tk.StringVar(value=initial_appearance[0])
    theme_choice = ttk.Combobox(appearance, textvariable=palette,
                                values=tuple(CHAT_PALETTES), state="readonly", width=8)
    theme_choice.pack(side="left", padx=4)
    ttk.Label(appearance, text="Yazı boyutu").pack(side="left", padx=4)
    font_size = tk.StringVar(value=str(initial_appearance[1]))
    size_choice = ttk.Combobox(appearance, textvariable=font_size,
                               values=CHAT_FONT_SIZES, state="readonly", width=4)
    size_choice.pack(side="left", padx=4)
    transcript = tk.Text(root, wrap="word", state="disabled", bg="#17283b",
                         fg="#eff6ff", font=("Segoe UI", 11), padx=15, pady=12,
                         relief="flat")
    transcript.pack(fill="both", expand=True, padx=24, pady=8)
    transcript.tag_configure("user", foreground="#77d9cc")
    transcript.tag_configure("assistant", foreground="#e9f5ff")

    def apply_appearance():
        colors = CHAT_PALETTES[palette.get()]
        size = int(font_size.get())
        if size not in CHAT_FONT_SIZES:
            return
        transcript.configure(bg=colors[0], fg=colors[1], font=("Segoe UI", size))
        transcript.tag_configure("user", foreground=colors[2])
        transcript.tag_configure("assistant", foreground=colors[3])

    theme_choice.bind("<<ComboboxSelected>>", lambda _: apply_appearance())
    size_choice.bind("<<ComboboxSelected>>", lambda _: apply_appearance())
    apply_appearance()

    def restore_appearance(path):
        theme, size = load_preferences(path)
        palette.set(theme)
        font_size.set(str(size))
        apply_appearance()

    def load_appearance():
        selected = filedialog.askopenfilename(parent=root, title="Görünüm ayarlarını aç",
                                              filetypes=[("Nova10 ayarları", "*.conf")])
        if not selected:
            return
        try:
            restore_appearance(selected)
            status.set("Görünüm ayarları yüklendi.")
        except (OSError, ValueError):
            status.set("Görünüm dosyası geçersiz veya okunamadı.")

    def save_appearance():
        selected = filedialog.asksaveasfilename(parent=root, title="Görünüm ayarlarını kaydet",
                                                defaultextension=".conf",
                                                filetypes=[("Nova10 ayarları", "*.conf")],
                                                confirmoverwrite=True)
        if not selected:
            return
        try:
            save_preferences(selected, palette.get(), int(font_size.get()))
            status.set("Görünüm ayarları kaydedildi.")
        except (OSError, ValueError):
            status.set("Görünüm ayarları kaydedilemedi; mevcut dosya korunuyor.")

    load_button = ttk.Button(appearance, text="Ayarları aç", command=load_appearance)
    load_button.pack(side="left", padx=4)
    save_button = ttk.Button(appearance, text="Ayarları kaydet", command=save_appearance)
    save_button.pack(side="left", padx=4)
    bottom = ttk.Frame(root, padding=10)
    bottom.pack(fill="x", padx=16, pady=(0, 12))
    prompt_text = tk.StringVar()
    prompt = ttk.Entry(bottom, textvariable=prompt_text)
    prompt.pack(side="left", fill="x", expand=True, padx=(0, 8))
    counter = ttk.Label(bottom, text="0 / 4096 bayt")
    counter.pack(side="left", padx=6)
    prompt_text.trace_add("write", lambda *_: counter.configure(
        text=f"{len(prompt_text.get().encode('utf-8'))} / {MAX_PROMPT} bayt"))

    commands = queue.Queue(maxsize=1)
    events = queue.Queue(maxsize=2)
    state = "idle"
    closing = False
    pending = ""
    pending_live_test = False
    live_check = None
    worker = None
    smoke_pass = False
    smoke_stage = 0

    def controls():
        idle = state == "idle" and not closing
        active = state == "ready" and not closing
        start_button.configure(state="normal" if idle else "disabled")
        choice.configure(state="readonly" if idle else "disabled")
        ollama_idle = idle and provider.get() == "ollama"
        model_entry.configure(state="normal" if ollama_idle else "disabled")
        inventory_button.configure(state="normal" if ollama_idle else "disabled")
        stop_button.configure(state="normal" if active else "disabled")
        prompt.configure(state="normal" if active else "disabled")
        send_button.configure(state="normal" if active else "disabled")
        reset_button.configure(state="normal" if active else "disabled")
        load_button.configure(state="normal" if idle else "disabled")
        save_button.configure(state="normal" if idle else "disabled")
        test_button.configure(state="normal" if active and provider.get() == "ollama"
                              and live_check is None else "disabled")

    def clear():
        transcript.configure(state="normal")
        transcript.delete("1.0", "end")
        transcript.configure(state="disabled")

    def append(label, text, tag):
        transcript.configure(state="normal")
        transcript.insert("end", label + "\n", tag)
        transcript.insert("end", text + "\n\n")
        transcript.configure(state="disabled")
        transcript.see("end")

    def refresh():
        nonlocal state, worker
        if state != "idle" or closing or provider.get() != "ollama":
            return
        model_entry.configure(values=())
        model.set("")
        state = "inventory"
        connection.set(inventory_status("pending"))
        status.set("Kurulu modeller sorgulanıyor…")
        controls()
        worker = threading.Thread(target=inventory, args=(binary, python, events))
        worker.start()

    def start():
        nonlocal state, worker, live_check
        selected = provider.get()
        tag = model.get()
        if state != "idle" or closing:
            return
        if selected not in ("fixture", "ollama"):
            status.set("Sağlayıcı seçin.")
            return
        if selected == "ollama" and (not MODEL.fullmatch(tag) or "cloud" in tag.lower()):
            status.set("Kurulu yerel modelin NAME:TAG etiketini girin.")
            return
        clear()
        live_check = None
        session_label.set("FIXTURE — GERÇEK AI DEĞİL" if selected == "fixture"
                          else "Ollama | " + tag)
        state = "busy"
        status.set("Oturum başlatılıyor…")
        controls()
        worker = threading.Thread(target=session, args=(
            binary, python, version, selected, tag, commands, events,
        ))
        worker.start()

    def request(kind, text="", live_test=False):
        nonlocal state, pending, pending_live_test
        if state != "ready":
            return
        pending = text
        pending_live_test = live_test
        state = "busy"
        controls()
        status.set("İşlem sürüyor…")
        commands.put_nowait((kind, text))

    def submit():
        if state != "ready" or closing:
            return
        text = prompt.get()
        if not text.strip() or len(text.encode("utf-8")) > MAX_PROMPT or any(
            unicodedata.category(ch) == "Cc" for ch in text
        ):
            status.set("Geçerli, en fazla 4096 UTF-8 bayt tek satır yazın.")
            return
        request(1, text)

    def test_model():
        nonlocal live_check
        if state != "ready" or closing or provider.get() != "ollama" or live_check is not None:
            return
        if transcript.get("1.0", "end-1c"):
            status.set("Test için önce Yeni sohbet düğmesiyle geçmişi temizleyin.")
            return
        live_check = ModelSmoke("NOVA" + secrets.token_hex(4).upper())
        request(1, live_check.prompts[0], live_test=True)
        status.set("Model testi 1/3: Türkçe yanıt…")

    def close():
        nonlocal closing
        closing = True
        if state == "idle":
            root.destroy()
        elif state == "ready":
            request(3)
        else:
            status.set("İşlem tamamlandığında kapatılacak.")
            controls()

    def poll():
        nonlocal state, pending, pending_live_test, live_check, smoke_stage, smoke_pass
        try:
            kind, text = events.get_nowait()
        except queue.Empty:
            root.after(POLL_MS, poll)
            return
        if kind in ("inventory", "inventory_failed"):
            worker.join()
            state = "idle"
            connection.set(inventory_status(kind, text))
            if kind == "inventory":
                model_entry.configure(values=text)
                status.set(f"{len(text)} desteklenen model bulundu. Model seçin."
                           if text else "Desteklenen yerel model bulunamadı.")
            else:
                model_entry.configure(values=())
                status.set(text)
            if closing:
                root.destroy()
                return
        elif kind in ("closed", "failed"):
            if kind == "failed" and provider.get() == "ollama":
                connection.set("Ollama: oturum hatası | yeniden kontrol edin")
            worker.join()
            state = "idle"
            session_label.set("Aktif oturum yok")
            pending_live_test = False
            live_check = None
            status.set(text or "Oturum kapandı.")
            if smoke:
                controls()
                smoke_pass = (smoke_pass and kind == "closed" and smoke_stage == 2
                              and str(start_button.cget("state")) == "normal"
                              and str(choice.cget("state")) == "readonly"
                              and str(stop_button.cget("state")) == "disabled"
                              and session_label.get() == "Aktif oturum yok")
            if closing or smoke:
                root.destroy()
                return
        else:
            state = "ready"
            next_test_prompt = None
            if kind == "ready":
                status.set("Deneme modu — AI değil." if provider.get() == "fixture"
                           else "Oturum hazır; model bağlantısı henüz sınanmadı.")
            elif kind == "reply":
                if provider.get() == "ollama":
                    connection.set("Ollama: sohbet yanıtı alındı | " + model.get())
                append("Siz", pending, "user")
                append("NOVA10", text, "assistant")
                if pending_live_test and live_check is not None:
                    step = live_check.stage + 1
                    result, next_test_prompt = live_check.advance(text)
                    if result == "fail":
                        status.set(f"Model testi: FAIL ({step}/3).")
                        live_check = None
                    elif result == "pass":
                        status.set("Model testi: PASS (3/3). Türkçe yanıt ve sohbet hafızası.")
                        live_check = None
                    else:
                        status.set(f"Model testi {step}/3 başarılı.")
                else:
                    status.set("Yanıt alındı.")
            elif kind == "reset":
                live_check = None
                clear()
                status.set("Sohbet geçmişi temizlendi.")
            elif kind == "context":
                live_check = None
                status.set("Model testi: FAIL (bağlam sınırı)." if pending_live_test else text)
            was_live_test = pending_live_test
            pending = ""
            pending_live_test = False
            controls()
            if kind == "reply" and not was_live_test:
                prompt.delete(0, "end")
            if closing:
                live_check = None
                request(3)
            elif next_test_prompt is not None:
                request(1, next_test_prompt, live_test=True)
                status.set(f"Model testi {live_check.stage + 1}/3: sohbet hafızası…")
            elif smoke:
                if kind == "ready" and smoke_stage == 0:
                    smoke_stage = 1
                    prompt.insert(0, "Merhaba Türkiye")
                    submit()
                elif kind == "reply" and smoke_stage == 1:
                    expected = "[FIXTURE - AI MODELİ DEĞİL] Girdi alındı: 16 UTF-8 bayt."
                    palette.set("Açık")
                    font_size.set("15")
                    apply_appearance()
                    appearance_ok = (transcript.cget("bg") == CHAT_PALETTES["Açık"][0]
                                     and int(root.tk.call("font", "actual",
                                         transcript.cget("font"), "-size")) == 15)
                    try:
                        with tempfile.TemporaryDirectory(prefix="nova10-ui-prefs-") as temporary:
                            path = Path(temporary).resolve() / "görünüm.conf"
                            save_preferences(path, palette.get(), int(font_size.get()))
                            palette.set("Koyu")
                            font_size.set("11")
                            apply_appearance()
                            restore_appearance(path)
                            appearance_ok = (appearance_ok
                                             and palette.get() == "Açık"
                                             and font_size.get() == "15"
                                             and transcript.cget("bg") == CHAT_PALETTES["Açık"][0])
                    except (OSError, ValueError):
                        appearance_ok = False
                    palette.set("Koyu")
                    font_size.set("11")
                    apply_appearance()
                    appearance_ok = appearance_ok and transcript.cget("bg") == CHAT_PALETTES["Koyu"][0]
                    if (appearance_ok and text == expected and expected in transcript.get("1.0", "end")
                            and root.winfo_ismapped()
                            and runtime_label.winfo_ismapped()
                            and "Python " + python_version in runtime_label.cget("text")
                            and "Tk " + tk_version in runtime_label.cget("text")
                            and connection.get() == inventory_status("unchecked")
                            and session_label.get() == "FIXTURE — GERÇEK AI DEĞİL"
                            and str(test_button.cget("state")) == "disabled"
                            and counter.cget("text") == "0 / 4096 bayt"
                            and title.cget("text") == "NOVA10  v" + version + "  |  Alpha"):
                        smoke_stage = 2
                        request(2)
                    else:
                        close()
                elif kind == "reset" and smoke_stage == 2:
                    smoke_pass = transcript.get("1.0", "end-1c") == ""
                    request(3)
        controls()
        root.after(POLL_MS, poll)

    start_button = ttk.Button(bar, text="Başlat", command=start)
    start_button.pack(side="left", padx=4)
    inventory_button = ttk.Button(bar, text="Modelleri listele", command=refresh)
    inventory_button.pack(side="left", padx=4)
    stop_button = ttk.Button(bar, text="Oturumu kapat", command=lambda: request(3))
    stop_button.pack(side="right", padx=4)
    reset_button = ttk.Button(bar, text="Yeni sohbet", command=lambda: request(2))
    reset_button.pack(side="right", padx=4)
    test_button = ttk.Button(bottom, text="Modeli test et", command=test_model)
    test_button.pack(side="right", padx=4)
    send_button = ttk.Button(bottom, text="Gönder", command=submit)
    send_button.pack(side="right")
    def select_provider():
        controls()
        if provider.get() == "ollama":
            status.set("Modelleri listele ile bağlantıyı kontrol edin ve bir model seçin.")
        elif provider.get() == "fixture":
            status.set("Başlat ile AI olmayan deneme oturumu açılır.")

    choice.bind("<<ComboboxSelected>>", lambda _: select_provider())
    prompt.bind("<Return>", lambda _: submit())
    root.protocol("WM_DELETE_WINDOW", close)
    controls()
    root.after(POLL_MS, poll)
    if smoke:
        provider.set("fixture")
        root.after(100, start)
        root.after(15000, close)
    root.mainloop()
    if smoke:
        return 0 if smoke_pass else 2
    return 0


def main():
    if len(sys.argv) not in (4, 5):
        return 2
    binary, version, mode = sys.argv[1:4]
    preferences = sys.argv[4] if len(sys.argv) == 5 else None
    python = str(Path(sys.executable))
    if not Path(binary).is_absolute() or not Path(binary).is_file():
        return 2
    if not Path(python).is_absolute() or mode not in ("normal", "smoke"):
        return 2
    if preferences is not None and (mode == "smoke" or not Path(preferences).is_absolute()):
        return 2
    return launch(binary, python, version, smoke=mode == "smoke", preferences=preferences)


if __name__ == "__main__":
    sys.exit(main())
