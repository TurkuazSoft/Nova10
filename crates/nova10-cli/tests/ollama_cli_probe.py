# Dosya Yolu: REPO_ROOT/crates/nova10-cli/tests/ollama_cli_probe.py
# Amac: Gercek CLI ve gomulu Python adaptoru icin uctan uca HTTP testi
# Modul - Python
# Version: 0.1.0
# Aciklama: Dedicated loopback fixture; never connects to an existing server
# Bagimli Oldugu Katman: Test | CLI | Intelligence

"""Synthetic HTTP provider, not an inference test. Requires unused port 11434."""

import argparse
import http.server
import json
import queue
import re
import runpy
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HOST = "127.0.0.1"
PORT = 11434
MODEL = "nova10-fixture:1"
OTHER_MODEL = "nova10-fixture:2"
PROMPTS = ["Merhaba Türkiye", "Beni hatırlıyor musun?", "Yeni sohbet"]
ANSWERS = ["Merhaba!", "Önceki mesajını hatırlıyorum.", "Yeni oturum."]
MAX_BODY = 262144


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


# @dev-id NOVA10-PY-ALPHA-004
# @purpose Actual binary, child interpreter, frame, HTTP and reset chain.
# @contract Synthetic exclusive loopback listener; no external traffic.
def probe(binary):
    require(binary.is_absolute() and binary.is_file(), "Absolute trusted binary required")
    python = Path(sys.executable)
    require(python.is_absolute() and python.is_file(), "Trusted Python required")
    gui = runpy.run_path(str(Path(__file__).resolve().parents[1] / "src" / "gui.py"))
    supported = gui["runtime_supported"]
    require(not supported((3, 9, 99)), "Old Python accepted")
    require(supported((3, 10, 0)) and supported((3, 14, 1)),
            "Supported Python rejected")
    status = gui["inventory_status"]
    require("henüz kontrol edilmedi" in status("unchecked"), "Unchecked readiness")
    require("kontrol ediliyor" in status("pending"), "Pending readiness")
    require("2 uyumlu model" in status("inventory", (MODEL, OTHER_MODEL)),
            "Nonempty inventory readiness")
    require("uyumlu model yok" in status("inventory", ()), "Empty inventory readiness")
    require("liste alınamadı" in status("inventory_failed", "error"),
            "Failed inventory readiness")
    encode_preferences = gui["encode_preferences"]
    parse_preferences = gui["parse_preferences"]
    save_preferences = gui["save_preferences"]
    load_preferences = gui["load_preferences"]
    # @dev-id NOVA10-GUI-009
    # @purpose Keep palette contrast regressions in the required platform checks.
    # @contract Source-token contrast only; not a full accessibility audit.
    def luminance(color):
        require(re.fullmatch(r"#[0-9a-fA-F]{6}", color) is not None,
                "Invalid palette color")
        channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
                  for v in channels]
        return sum(v * weight for v, weight in zip(linear, (0.2126, 0.7152, 0.0722)))

    palettes = gui["CHAT_PALETTES"]
    require(set(palettes) == {"Açık", "Koyu", "Turkuaz"}, "Unexpected palette inventory")
    contrast_pairs = (
        (1, 0, 4.5), (2, 0, 4.5), (3, 0, 4.5), (1, 4, 4.5),
        (5, 4, 4.5), (1, 6, 4.5), (9, 8, 4.5),
        (7, 6, 3.0), (7, 0, 3.0), (2, 0, 3.0),
    )
    for theme, palette in palettes.items():
        require(len(palette) == 11, "Unexpected palette token count")
        for foreground, background, minimum in contrast_pairs:
            low, high = sorted((luminance(palette[foreground]), luminance(palette[background])))
            require((high + 0.05) / (low + 0.05) >= minimum,
                    f"Palette contrast failed: {theme} {foreground}/{background}")
    resolve_theme = gui["resolve_theme"]
    auto = gui["AUTO_THEME"]
    for minute, expected in [(0, "Koyu"), (419, "Koyu"), (420, "Açık"),
                             (1139, "Açık"), (1140, "Koyu"), (1439, "Koyu")]:
        require(resolve_theme(auto, minute, "07:00", "19:00") == expected,
                "Default automatic boundary")
    for minute, expected in [(0, "Açık"), (359, "Açık"), (360, "Koyu"),
                             (1199, "Koyu"), (1200, "Açık")]:
        require(resolve_theme(auto, minute, "20:00", "06:00") == expected,
                "Overnight automatic boundary")
    for selection in ("Açık", "Koyu", "Turkuaz"):
        for minute in (0, 420, 1140):
            require(resolve_theme(selection, minute, "07:00", "19:00") == selection,
                    "Manual selection changed by clock")
    for selection in (auto, "Açık", "Koyu", "Turkuaz"):
        for size in (11, 13, 15, 17):
            require(parse_preferences(encode_preferences(selection, size, "08:30", "21:45"))
                    == (selection, size, "08:30", "21:45"), "Appearance v2 round trip")
    for light, dark in [("07:00", "07:00"), ("24:00", "19:00"),
                        ("7:00", "19:00"), ("07:00", "19:60")]:
        try:
            resolve_theme(auto, 0, light, dark)
        except ValueError:
            pass
        else:
            raise RuntimeError("Invalid transition time accepted")
    require(gui["DEFAULT_APPEARANCE"] == (auto, 11, "07:00", "19:00"),
            "Default automatic appearance")
    require(parse_preferences(b"NOVA10-APPEARANCE/1\ntheme=light\nfont=15\n")
            == ("Açık", 15, "07:00", "19:00"), "Legacy light preference migration")
    require(parse_preferences(b"NOVA10-APPEARANCE/1\r\ntheme=dark\r\nfont=11\r\n")
            == ("Koyu", 11, "07:00", "19:00"), "Appearance CRLF")
    for bad in [
        b"", b"x" * 129, b"\xff",
        b"NOVA10-APPEARANCE/2\ntheme=dark\nfont=11\n",
        b"NOVA10-APPEARANCE/1\ntheme=dark\nfont=999\n",
        b"NOVA10-APPEARANCE/1\ntheme=dark\nfont=11\npython=evil\n",
        b"NOVA10-APPEARANCE/1\ntheme=dark\nfont=11",
    ]:
        try:
            parse_preferences(bad)
        except ValueError:
            pass
        else:
            raise RuntimeError("Invalid appearance accepted")
    with tempfile.TemporaryDirectory(prefix="nova10-appearance-") as temporary:
        root = Path(temporary).resolve()
        folder = root / "Türkçe görünüm"
        folder.mkdir()
        path = folder / "appearance.conf"
        save_preferences(path, "Açık", 15)
        require(load_preferences(path) == ("Açık", 15, "07:00", "19:00"), "Saved appearance")
        save_preferences(path, "Koyu", 17)
        require(load_preferences(path) == ("Koyu", 17, "07:00", "19:00"), "Updated appearance")
        save_preferences(path, auto, 17, "20:30", "05:45")
        require(load_preferences(path) == (auto, 17, "20:30", "05:45"), "Saved automatic schedule")
        save_preferences(path, "Koyu", 17)
        invalid = folder / "other.conf"
        invalid.write_bytes(b"unrelated user file")
        for rejected in [invalid, folder / "wrong.txt", Path("relative.conf")]:
            try:
                save_preferences(rejected, "Koyu", 11)
            except (OSError, ValueError):
                pass
            else:
                raise RuntimeError("Unsafe appearance destination accepted")
        require(invalid.read_bytes() == b"unrelated user file", "Unrelated file changed")
        require(sorted(p.name for p in folder.iterdir()) == ["appearance.conf", "other.conf"],
                "Unexpected appearance staging file")
        if sys.platform != "win32":
            link = folder / "link.conf"
            link.symlink_to(path)
            try:
                save_preferences(link, "Açık", 11)
            except ValueError:
                pass
            else:
                raise RuntimeError("Linked appearance destination accepted")
            require(load_preferences(path) == ("Koyu", 17, "07:00", "19:00"), "Linked target changed")
    live_answer_ok = gui["live_answer_ok"]
    for valid in ["Ankara", " ANKARA ", "ankara.", "Ankara!"]:
        require(live_answer_ok(valid), "Expected Turkish live answer rejected")
    for invalid in ["", "İstanbul", "[FIXTURE] Ankara", "Ankara değil", "Ankara veya İzmir"]:
        require(not live_answer_ok(invalid), "Incorrect Turkish live answer accepted")
    token = "NOVA0123ABCD"
    smoke_type = gui["ModelSmoke"]
    smoke = smoke_type(token)
    require(smoke.advance("Ankara.") == ("next", smoke.prompts[1]), "Factual smoke step")
    require(smoke.advance("TAMAM") == ("next", smoke.prompts[2]), "Acknowledgement smoke step")
    require(smoke.advance(token) == ("pass", None), "Memory smoke step")
    for replies in [("İstanbul",), ("Ankara", "Hayır"), ("Ankara", "TAMAM", "NOVA00000000")]:
        failed = smoke_type(token)
        for reply in replies:
            result = failed.advance(reply)
        require(result == ("fail", None), "Incorrect model smoke accepted")
        try:
            failed.advance("Ankara")
        except ValueError:
            pass
        else:
            raise RuntimeError("Failed smoke was restarted")
    try:
        smoke_type("invalid")
    except ValueError:
        pass
    else:
        raise RuntimeError("Invalid synthetic token accepted")
    parse_inventory = gui["parse_inventory"]
    prefix = "Ollama: bağlantı başarılı.\n"
    require(parse_inventory((prefix + MODEL + "\n" + OTHER_MODEL + "\n").encode())
            == (MODEL, OTHER_MODEL), "GUI inventory parse mismatch")
    require(parse_inventory((prefix + "Desteklenen model etiketi bulunamadı.\n").encode())
            == (), "GUI empty inventory mismatch")
    for invalid in [
        b"", b"\xff", b"x" * 16513,
        (prefix + MODEL).encode(),
        (prefix + MODEL + "\n" + MODEL + "\n").encode(),
        (prefix + OTHER_MODEL + "\n" + MODEL + "\n").encode(),
        (prefix + "remote:cloud\n").encode(),
        (prefix + "https://invalid:1\n").encode(),
        ("Unexpected status\n" + MODEL + "\n").encode(),
    ]:
        try:
            parse_inventory(invalid)
        except ValueError:
            pass
        else:
            raise RuntimeError("GUI accepted invalid inventory")
    requests = []
    bad_response = False
    inventory_failure = False
    framed_reply = False
    memory_smoke = False
    multiline = "Birinci satır\n/exit\nİkinci satır"

    class Handler(http.server.BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def send_json(self, status, data):
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            requests.append(("GET", self.path, None))
            if inventory_failure or self.path != "/api/tags":
                self.send_json(404, {})
                return
            self.send_json(200, {"models": [
                {"name": OTHER_MODEL}, {"name": MODEL}, {"name": "remote:cloud"},
            ]})

        def do_POST(self):
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= MAX_BODY:
                self.send_json(400, {})
                return
            body = json.loads(self.rfile.read(size).decode("utf-8"))
            requests.append(("POST", self.path, body))
            if self.path != "/api/chat":
                self.send_json(404, {})
                return
            if bad_response:
                message = {"role": "assistant", "content": "Do not print",
                           "tool_calls": [{"function": {"name": "execute"}}]}
            elif framed_reply:
                message = {"role": "assistant", "content": multiline}
            elif memory_smoke:
                prompt = body["messages"][-1]["content"]
                reply = ["Ankara", "TAMAM", token][smoke.prompts.index(prompt)]
                message = {"role": "assistant", "content": reply}
            else:
                prompt = body["messages"][-1]["content"]
                message = {"role": "assistant", "content": ANSWERS[PROMPTS.index(prompt)]}
            self.send_json(200, {"model": MODEL, "done": True, "message": message})

        def log_message(self, *_):
            pass

    class ExclusiveServer(http.server.HTTPServer):
        allow_reuse_address = False
        allow_reuse_port = False

        def server_bind(self):
            if sys.platform == "win32":
                import socket
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

    def run(arguments, input_text="", expected_code=0):
        completed = subprocess.run(
            [str(binary), *arguments, "--python", str(python)],
            input=input_text.encode("utf-8"), capture_output=True,
            timeout=25, check=False,
        )
        require(completed.returncode == expected_code, "Unexpected canonical CLI exit code")
        return completed.stdout.decode("utf-8").splitlines()

    # Bind before invoking CLI; an occupied port is failure, not fallback.
    with ExclusiveServer((HOST, PORT), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            lines = run(["models", "--provider", "ollama"])
            require(lines == ["Ollama: bağlantı başarılı.", MODEL, OTHER_MODEL], "Inventory mismatch")
            require(requests == [("GET", "/api/tags", None)], "Unexpected inventory traffic")
            requests.clear()

            events = queue.Queue(maxsize=1)
            gui["inventory"](str(binary), str(python), events)
            require(events.get_nowait() == ("inventory", (MODEL, OTHER_MODEL)),
                    "GUI worker did not return exact model inventory")
            require(requests == [("GET", "/api/tags", None)], "Unexpected GUI inventory traffic")
            requests.clear()
            inventory_failure = True
            gui["inventory"](str(binary), str(python), events)
            require(events.get_nowait()[0] == "inventory_failed",
                    "GUI worker did not distinguish failed inventory")
            require(requests == [("GET", "/api/tags", None)], "GUI inventory failure retried")
            requests.clear()
            inventory_failure = False

            arguments = ["chat", "--interactive", "--provider", "ollama", "--model", MODEL]
            lines = run(arguments, "\n".join([PROMPTS[0], PROMPTS[1], "/reset", PROMPTS[2], "/exit", "ignored", ""]))
            require(lines == [ANSWERS[0], ANSWERS[1], "Sohbet geçmişi temizlendi.", ANSWERS[2]],
                    "Interactive output mismatch")
            expected = [
                [{"role": "user", "content": PROMPTS[0]}],
                [{"role": "user", "content": PROMPTS[0]},
                 {"role": "assistant", "content": ANSWERS[0]},
                 {"role": "user", "content": PROMPTS[1]}],
                [{"role": "user", "content": PROMPTS[2]}],
            ]
            require(len(requests) == len(expected), "Wrong number of chat requests")
            for (method, path, body), messages in zip(requests, expected):
                require(method == "POST" and path == "/api/chat", "Unexpected route")
                require(body == {"model": MODEL, "messages": messages, "stream": False,
                                 "options": {"num_predict": 512}}, "Conversation contract mismatch")
            requests.clear()

            def frame(kind, text=""):
                payload = bytes([kind]) + text.encode("utf-8")
                return len(payload).to_bytes(4, "big") + payload

            framed_reply = True
            completed = subprocess.run(
                [str(binary), "chat", "--interactive", "--framed", "--provider",
                 "ollama", "--model", MODEL, "--python", str(python)],
                input=frame(1, PROMPTS[0]) + frame(2) + frame(3),
                capture_output=True, timeout=25, check=False,
            )
            version = subprocess.run(
                [str(binary), "--version"], capture_output=True, timeout=5, check=True,
            ).stdout.decode("utf-8").strip().removeprefix("NOVA10 ")
            expected = (b"NOVA10-UI/1\n" + frame(5, version + "\nollama")
                        + frame(1, multiline) + frame(2) + frame(3))
            require(completed.returncode == 0 and completed.stdout == expected,
                    "Multiline presentation frame mismatch")
            require(len(requests) == 1, "Presentation controls must not send HTTP")
            requests.clear()
            framed_reply = False

            memory_smoke = True
            commands = queue.Queue(maxsize=4)
            events = queue.Queue(maxsize=5)
            for prompt in smoke.prompts:
                commands.put_nowait((1, prompt))
            commands.put_nowait((3, ""))
            gui_worker = threading.Thread(
                target=gui["session"],
                args=(str(binary), str(python), version, "ollama", MODEL, commands, events),
                daemon=True,
            )
            gui_worker.start()
            gui_worker.join(30)
            require(not gui_worker.is_alive(), "GUI memory smoke worker did not exit")
            require([events.get_nowait() for _ in range(5)] == [
                ("ready", ""), ("reply", "Ankara"), ("reply", "TAMAM"),
                ("reply", token), ("closed", ""),
            ], "GUI worker memory smoke events")
            require(events.empty() and commands.empty(), "Unexpected GUI smoke event")
            require(len(requests) == 3, "Unexpected model smoke HTTP count")
            history = []
            for index, (method, path, body) in enumerate(requests):
                history.append({"role": "user", "content": smoke.prompts[index]})
                require(method == "POST" and path == "/api/chat"
                        and body["model"] == MODEL and body["messages"] == history,
                        "GUI memory smoke lost ordered context")
                history.append({"role": "assistant", "content": ["Ankara", "TAMAM", token][index]})
            requests.clear()
            # Test the packaged live-check script against the same exclusive
            # synthetic server; no model inference or external network.
            live = runpy.run_path(str(Path(__file__).resolve().with_name("ollama_live_probe.py")))
            require(live["prompts_for"](token) == smoke.prompts, "GUI and CLI smoke prompts diverged")
            live["probe"](binary, python, MODEL, token)
            require(len(requests) == 3, "Live probe must send exactly three model turns")
            history = []
            for index, (method, path, body) in enumerate(requests):
                history.append({"role": "user", "content": smoke.prompts[index]})
                require(method == "POST" and path == "/api/chat"
                        and body["model"] == MODEL and body["messages"] == history,
                        "Live probe lost ordered context")
                history.append({"role": "assistant", "content": ["Ankara", "TAMAM", token][index]})
            requests.clear()
            prefix = b"NOVA10-UI/1\n" + frame(5, version + "\nollama")
            valid = prefix + frame(1, "Ankara.") + frame(1, "TAMAM") + frame(1, token) + frame(3)
            live["verify_transcript"](valid, version, token)
            for invalid in (
                prefix + frame(1, "Ankara değil") + frame(1, "TAMAM") + frame(1, token) + frame(3),
                prefix + frame(1, "Ankara") + frame(1, "TAMAM\n" + token) + frame(1, token) + frame(3),
                prefix + frame(1, "Ankara") + frame(1, "TAMAM") + frame(1, "NOVAFFFFFFFF") + frame(3),
                prefix + frame(1, "Ankara") + frame(4, "CONTEXT_LIMIT") + frame(3),
                valid[:-1], valid + b"x",
                b"NOVA10-UI/1\n" + frame(5, version + "\nfixture") + valid[len(prefix):],
                prefix + (16386).to_bytes(4, "big"),
            ):
                try:
                    live["verify_transcript"](invalid, version, token)
                except ValueError:
                    pass
                else:
                    raise RuntimeError("Invalid live-check transcript accepted")
            memory_smoke = False

            bad_response = True
            lines = run(["chat", "--provider", "ollama", "--model", MODEL],
                        PROMPTS[0] + "\n", expected_code=2)
            require(not lines and len(requests) == 1, "Tool response must fail without retry")
        finally:
            server.shutdown()
            thread.join(5)
            require(not thread.is_alive(), "Fixture thread did not stop")
    print("[PASS] Actual CLI -> embedded Python -> synthetic Ollama HTTP; inventory, history, reset, multiline frames, tool rejection")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    probe(parser.parse_args().binary)


if __name__ == "__main__":
    main()
