import cgi
import gc
import json
import subprocess
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from config import BASE_DIR, OUTPUT_DIR

RECORDER_HTML = BASE_DIR / "web" / "couple_recorder.html"
PYTHON_BIN = BASE_DIR / ".venv" / "bin" / "python"
WORK_DIR = OUTPUT_DIR / "_work_qwen3_couple_v2"
WORK_DIR.mkdir(parents=True, exist_ok=True)
REFS_JSON = WORK_DIR / "refs.json"

VOICE_FILES = {
    "wife": BASE_DIR / "wife_voice_v2.wav",
    "husband": BASE_DIR / "my_voice_v2.wav",
}


def load_refs() -> dict:
    if REFS_JSON.exists():
        return json.loads(REFS_JSON.read_text(encoding="utf-8"))
    return {}


def save_refs(data: dict) -> None:
    REFS_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def get_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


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

        if path == "/api/status":
            refs = load_refs()
            self._send_json(
                200,
                {
                    "wife": VOICE_FILES["wife"].exists() and "wife" in refs,
                    "husband": VOICE_FILES["husband"].exists() and "husband" in refs,
                },
            )
            return

        if path.startswith("/output/") and path.endswith(".mp3"):
            mp3 = OUTPUT_DIR / Path(path).name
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
        if self.path == "/api/save-voice":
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
                role = form.getvalue("role", "").strip()
                if role not in VOICE_FILES:
                    self._send_json(400, {"error": f"Unknown role: {role}"})
                    return
                ref_text = form.getvalue("ref_text", "").strip()
                audio_item = form["audio"]

                raw_webm = WORK_DIR / f"{role}_upload.webm"
                raw_webm.write_bytes(audio_item.file.read())
                out_wav = VOICE_FILES[role]

                # Trim leading/trailing dead silence, highpass 80Hz, normalize to 24kHz mono WAV
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-loglevel", "error",
                        "-i", str(raw_webm),
                        "-af", (
                            "highpass=f=80,"
                            "silenceremove=start_periods=1:start_silence=0.1:start_threshold=-35dB,"
                            "areverse,silenceremove=start_periods=1:start_silence=0.1:start_threshold=-35dB,areverse,"
                            "loudnorm=I=-16:TP=-1.5:LRA=11"
                        ),
                        "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le",
                        str(out_wav),
                    ],
                    check=True,
                )
                dur = get_duration(out_wav)
                # For free-form unscripted recording (husband), auto-transcribe with Gemini so ref_text matches 100%
                if role == "husband" or "免看稿" in ref_text or not ref_text:
                    from google import genai
                    from google.genai import types
                    from config import GEMINI_API_KEY, SCRIPT_MODEL
                    gclient = genai.Client(api_key=GEMINI_API_KEY)
                    resp = gclient.models.generate_content(
                        model=SCRIPT_MODEL,
                        contents=[
                            "請精準逐字轉錄這段台灣中文語音（保留標點符號與英文專有名詞，不要加任何額外說明）：",
                            types.Part.from_bytes(data=out_wav.read_bytes(), mime_type="audio/wav"),
                        ],
                        config=types.GenerateContentConfig(temperature=0.0),
                    )
                    ref_text = resp.text.strip()
                    print(f"[recorder] Auto-transcribed {role}: {ref_text}", flush=True)
                refs = load_refs()
                refs[role] = {"wav": str(out_wav), "ref_text": ref_text, "duration": dur}
                save_refs(refs)
                self._send_json(200, {"ok": True, "file": out_wav.name, "duration": dur, "ref_text": ref_text})
            except Exception as e:
                self._send_json(500, {"error": str(e)})
            return

        if self.path == "/api/synthesize":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                model_key = payload.get("model", "0.6b")
                wife_text = payload.get("wife_text", "").strip()
                husband_text = payload.get("husband_text", "").strip()

                refs = load_refs()
                if not (VOICE_FILES["wife"].exists() and "wife" in refs):
                    self._send_json(400, {"error": "請先錄製並儲存太太的聲音"})
                    return
                if not (VOICE_FILES["husband"].exists() and "husband" in refs):
                    self._send_json(400, {"error": "請先錄製並儲存你的聲音"})
                    return

                job_file = WORK_DIR / "job.json"
                out_name = f"tts_compare_local_qwen3_{model_key}_couple_v2.mp3"
                out_mp3 = OUTPUT_DIR / out_name
                job_file.write_text(
                    json.dumps(
                        {
                            "model": model_key,
                            "wife_wav": str(VOICE_FILES["wife"]),
                            "wife_ref_text": refs["wife"]["ref_text"],
                            "wife_text": wife_text,
                            "husband_wav": str(VOICE_FILES["husband"]),
                            "husband_ref_text": refs["husband"]["ref_text"],
                            "husband_text": husband_text,
                            "out_mp3": str(out_mp3),
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )

                t0 = time.time()
                worker_code = r'''
import gc, json, re, subprocess, sys
from pathlib import Path
import mlx.core as mx
import numpy as np
import soundfile as sf
from opencc import OpenCC
from mlx_audio.tts.utils import load_model

job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
cc = OpenCC("t2s")
use_17b = job["model"] == "1.7b"
model_id = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-6bit" if use_17b else "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit"

mx.set_cache_limit(512 * 1024 * 1024)
mx.set_memory_limit((6 if use_17b else 5) * 1024 * 1024 * 1024)

def split_full_sentences(text):
    parts = [p.strip() for p in re.split(r"(?<=[。！？!?])", text) if p.strip()]
    merged, buf = [], ""
    for p in parts:
        if buf:
            merged.append(buf + p)
            buf = ""
        elif len(p) < 12:
            buf = p
        else:
            merged.append(p)
    if buf:
        if merged:
            merged[-1] += buf
        else:
            merged.append(buf)
    return merged or [text]

def crossfade_concat(parts, sr=24000, fade_ms=20):
    if len(parts) == 1:
        return parts[0]
    fade = int(sr * fade_ms / 1000)
    out = parts[0]
    for nxt in parts[1:]:
        if len(out) > fade and len(nxt) > fade:
            t = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            out = np.concatenate([out[:-fade], out[-fade:] * (1.0 - t) + nxt[:fade] * t, nxt[fade:]])
        else:
            out = np.concatenate([out, nxt])
    return out

model = load_model(model_id)
work = Path("output/_work_qwen3_couple_v2")
pause = Path("assets/short_pause.wav")

turns = [
    (job["wife_wav"], cc.convert(job["wife_ref_text"]), job["wife_text"]),
    (job["husband_wav"], cc.convert(job["husband_ref_text"]), job["husband_text"]),
]
wavs = []
for idx, (ref_wav, ref_text, text) in enumerate(turns):
    parts_audio = []
    sr = 24000
    for s in split_full_sentences(text):
        chunks = []
        for res in model.generate(
            text=cc.convert(s),
            lang_code="chinese",
            ref_audio=ref_wav,
            ref_text=ref_text,
            temperature=0.60,
            top_p=0.82,
            repetition_penalty=1.05,
            max_tokens=320,
        ):
            chunks.append(np.array(res.audio, dtype=np.float32))
            if hasattr(res, "sample_rate") and res.sample_rate:
                sr = res.sample_rate
        if chunks:
            parts_audio.append(np.concatenate(chunks, axis=-1).squeeze())
        mx.clear_cache()
        gc.collect()
    audio = crossfade_concat(parts_audio, sr=sr, fade_ms=20)
    raw_wav = work / f"gen_{idx}_raw.wav"
    norm_wav = work / f"gen_{idx}.wav"
    sf.write(str(raw_wav), audio, sr)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_wav), "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le", str(norm_wav)],
        check=True,
    )
    wavs.append(norm_wav)

concat = work / "concat.txt"
concat.write_text(f"file '{wavs[0].resolve()}'\nfile '{pause.resolve()}'\nfile '{wavs[1].resolve()}'\n", encoding="utf-8")
subprocess.run(
    [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(concat),
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
        "-ar", "44100", "-ac", "1", "-b:a", "128k",
        job["out_mp3"],
    ],
    check=True,
)
'''
                proc = subprocess.run(
                    [str(PYTHON_BIN), "-c", worker_code, str(job_file)],
                    cwd=str(BASE_DIR),
                    capture_output=True,
                    text=True,
                )
                if proc.returncode != 0:
                    err = (proc.stderr or proc.stdout or "Unknown error")[-600:]
                    self._send_json(500, {"error": err})
                    return

                elapsed = round(time.time() - t0, 1)
                self._send_json(200, {"ok": True, "audio_url": f"/output/{out_name}", "file": out_name, "elapsed": elapsed})
            except Exception as e:
                self._send_json(500, {"error": str(e)})
            return

        self.send_error(404)


if __name__ == "__main__":
    port = 8766
    print(f"Couple Recorder Server running at http://127.0.0.1:{port}", flush=True)
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
