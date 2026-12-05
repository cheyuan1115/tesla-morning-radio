import cgi
import json
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from config import BASE_DIR, OUTPUT_DIR

RECORDER_HTML = BASE_DIR / "web" / "recorder.html"
PYTHON_BIN = BASE_DIR / ".venv" / "bin" / "python"


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            data = RECORDER_HTML.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if path == "/output/my_voice_test.mp3":
            mp3 = OUTPUT_DIR / "my_voice_test.mp3"
            if not mp3.exists():
                self.send_error(404)
                return
            data = mp3.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        self.send_error(404)

    def do_POST(self) -> None:
        if self.path != "/api/clone":
            self.send_error(404)
            return

        try:
            ctype, pdict = cgi.parse_header(self.headers.get("Content-Type", ""))
            if ctype != "multipart/form-data":
                self._send_json(400, {"error": "Expected multipart/form-data"})
                return

            form = cgi.FieldStorage(
                fp=self.rfile,
                headers=self.headers,
                environ={"REQUEST_METHOD": "POST", "CONTENT_TYPE": self.headers["Content-Type"]},
            )
            audio_item = form["audio"]
            ref_text = form.getvalue("ref_text", "").strip()
            gen_text = form.getvalue("gen_text", "").strip()

            raw_upload = BASE_DIR / "fish_train_upload.webm"
            raw_upload.write_bytes(audio_item.file.read())

            # Convert uploaded webm to clean 44.1kHz WAV
            saved_wav = BASE_DIR / "fish_train_1min.wav"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-i", str(raw_upload),
                    "-ar", "44100", "-ac", "1", "-acodec", "pcm_s16le",
                    str(saved_wav),
                ],
                check=True,
            )

            out_mp3 = OUTPUT_DIR / "my_voice_test.mp3"
            cmd = [
                str(PYTHON_BIN),
                str(BASE_DIR / "fish_train_and_test.py"),
                str(saved_wav),
                "--title", "Tesla Radio Custom Voice",
                "--text", gen_text,
                "--out", str(out_mp3),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0:
                err_msg = (proc.stderr or proc.stdout or "Unknown error")[-600:]
                self._send_json(500, {"error": err_msg})
                return

            self._send_json(200, {"ok": True, "audio_url": "/output/my_voice_test.mp3"})
        except Exception as e:
            self._send_json(500, {"error": str(e)})


if __name__ == "__main__":
    port = 8765
    print(f"Recorder server running at http://localhost:{port}", flush=True)
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
