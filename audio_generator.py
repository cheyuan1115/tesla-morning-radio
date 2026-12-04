import concurrent.futures
import subprocess
import time
import wave
from pathlib import Path
from typing import Dict, List, Tuple

from google import genai
from google.genai import types

from config import (
    ASSETS_DIR,
    GEMINI_API_KEY,
    HOST_A_VOICE,
    HOST_B_VOICE,
    TTS_MODEL,
)

TTS_PROMPT_PREFIX = (
    "請用道地、自然親切的台灣國語口音朗讀以下雙人晨間 Podcast 對談："
    "溫暖從容、輕鬆有質感、節奏流暢，不要過度亢奮或誇張大喊；"
    "HostA（女性）與 HostB（男性）聲線必須全程鮮明區分，絕對不可混淆或用同一聲音自問自答，"
    "兩位都請保持自然柔和的台灣口音，男聲請保持溫潤沉穩的台灣男聲，絕對不要捲舌、兒化音或大陸播音腔；"
    "句中的英文專有名詞與縮寫（如 NVIDIA、TSMC、Fed、S&P 500、AI、NATO）請用自然標準的英文發音：\n\n"
)


def _get_client() -> genai.Client:
    if not GEMINI_API_KEY:
        raise RuntimeError("Missing GEMINI_API_KEY or GOOGLE_API_KEY environment variable.")
    return genai.Client(
        api_key=GEMINI_API_KEY,
        http_options=types.HttpOptions(api_version="v1beta", timeout=120_000),
    )


def _chunk_dialogue(dialogue: List[Dict[str, str]], max_chars: int = 650) -> List[List[Dict[str, str]]]:
    """Split dialogue turns into TTS-friendly chunks (~2.5-3.5 min each)."""
    chunks: List[List[Dict[str, str]]] = []
    current: List[Dict[str, str]] = []
    current_len = 0

    for turn in dialogue:
        turn_len = len(turn["text"])
        if current and (current_len + turn_len > max_chars):
            chunks.append(current)
            current = [turn]
            current_len = turn_len
        else:
            current.append(turn)
            current_len += turn_len

    if current:
        chunks.append(current)
    return chunks


def _save_pcm_as_wav(pcm_bytes: bytes, wav_path: Path, sample_rate: int = 24000) -> None:
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit signed PCM
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)


def _synthesize_chunk(client: genai.Client, chunk: List[Dict[str, str]], out_wav: Path) -> None:
    """Call Gemini Multi-Speaker TTS for one chunk with retries."""
    transcript = "\n".join(f"{t['speaker']}: {t['text']}" for t in chunk)
    full_prompt = TTS_PROMPT_PREFIX + transcript

    config = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(
            multi_speaker_voice_config=types.MultiSpeakerVoiceConfig(
                speaker_voice_configs=[
                    types.SpeakerVoiceConfig(
                        speaker="HostA",
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                voice_name=HOST_A_VOICE
                            )
                        ),
                    ),
                    types.SpeakerVoiceConfig(
                        speaker="HostB",
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                voice_name=HOST_B_VOICE
                            )
                        ),
                    ),
                ]
            )
        ),
    )

    last_err = None
    for attempt in range(1, 5):
        try:
            resp = client.models.generate_content(
                model=TTS_MODEL,
                contents=full_prompt,
                config=config,
            )
            part = resp.candidates[0].content.parts[0]
            pcm_bytes = part.inline_data.data
            if not pcm_bytes:
                raise RuntimeError("Empty audio data returned from Gemini TTS")
            _save_pcm_as_wav(pcm_bytes, out_wav, sample_rate=24000)
            return
        except Exception as e:
            last_err = e
            wait_sec = 5 * (2 ** (attempt - 1))
            print(f"[tts] Attempt {attempt} failed: {e}. Retrying in {wait_sec}s...")
            time.sleep(wait_sec)

    raise RuntimeError(f"TTS chunk synthesis failed after retries: {last_err}")


def _ensure_stings() -> Dict[str, Path]:
    """Generate clean, royalty-free broadcast stings (intro, transition, outro, silence) using ffmpeg."""
    intro = ASSETS_DIR / "intro_sting.wav"
    transition = ASSETS_DIR / "transition_chime.wav"
    outro = ASSETS_DIR / "outro_sting.wav"
    pause = ASSETS_DIR / "short_pause.wav"

    if not intro.exists():
        # Warm C-major-9 ambient chord fade-in/out (2.8s)
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-f", "lavfi", "-i", "sine=frequency=261.63:duration=2.8",
                "-f", "lavfi", "-i", "sine=frequency=329.63:duration=2.8",
                "-f", "lavfi", "-i", "sine=frequency=392.00:duration=2.8",
                "-f", "lavfi", "-i", "sine=frequency=493.88:duration=2.8",
                "-filter_complex",
                "[0:a][1:a][2:a][3:a]amix=inputs=4:duration=longest,"
                "volume=0.14,afade=t=in:st=0:d=0.4,afade=t=out:st=1.8:d=1.0,"
                "aresample=24000,aformat=sample_fmts=s16:channel_layouts=mono",
                str(intro),
            ],
            check=True,
        )

    if not transition.exists():
        # Soft two-tone radio transition chime (1.1s)
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-f", "lavfi", "-i", "sine=frequency=523.25:duration=0.45",
                "-f", "lavfi", "-i", "sine=frequency=659.25:duration=0.65",
                "-filter_complex",
                "[0:a]afade=t=in:st=0:d=0.05,afade=t=out:st=0.25:d=0.2,volume=0.12[a0];"
                "[1:a]afade=t=in:st=0:d=0.05,afade=t=out:st=0.35:d=0.3,volume=0.12[a1];"
                "[a0][a1]concat=n=2:v=0:a=1,aresample=24000,aformat=sample_fmts=s16:channel_layouts=mono",
                str(transition),
            ],
            check=True,
        )

    if not outro.exists():
        # Warm resolving chord fade-out (3.0s)
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-f", "lavfi", "-i", "sine=frequency=261.63:duration=3.0",
                "-f", "lavfi", "-i", "sine=frequency=329.63:duration=3.0",
                "-f", "lavfi", "-i", "sine=frequency=392.00:duration=3.0",
                "-filter_complex",
                "[0:a][1:a][2:a]amix=inputs=3:duration=longest,"
                "volume=0.14,afade=t=in:st=0:d=0.3,afade=t=out:st=1.6:d=1.4,"
                "aresample=24000,aformat=sample_fmts=s16:channel_layouts=mono",
                str(outro),
            ],
            check=True,
        )

    if not pause.exists():
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                "-t", "0.35",
                "-acodec", "pcm_s16le",
                str(pause),
            ],
            check=True,
        )

    return {
        "intro": intro,
        "transition": transition,
        "outro": outro,
        "pause": pause,
    }


def get_audio_duration_seconds(audio_path: Path) -> float:
    """Return duration of an audio file in seconds using ffprobe."""
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(audio_path),
        ],
        text=True,
    ).strip()
    return float(out)


def generate_episode_audio(episode_script: Dict, out_mp3: Path, work_dir: Path, max_workers: int = 3) -> float:
    """Synthesize all dialogue chunks with Gemini TTS (in parallel) and mix into a loudness-normalized MP3."""
    work_dir.mkdir(parents=True, exist_ok=True)
    stings = _ensure_stings()

    playlist: List[Path] = [stings["intro"], stings["pause"]]
    segments = episode_script.get("segments", [])

    # Build ordered playlist and list of synthesis jobs
    jobs: List[Tuple[int, str, List[Dict[str, str]], Path]] = []
    job_idx = 0

    for seg_idx, seg in enumerate(segments):
        dialogue = seg.get("dialogue", [])
        if not dialogue:
            continue

        if seg_idx > 0:
            playlist.append(stings["pause"])
            playlist.append(stings["transition"])
            playlist.append(stings["pause"])

        chunks = _chunk_dialogue(dialogue, max_chars=500)
        for c_idx, chunk in enumerate(chunks):
            job_idx += 1
            wav_path = work_dir / f"seg{seg_idx:02d}_chunk{c_idx:02d}.wav"
            jobs.append((job_idx, seg["title"], chunk, wav_path))
            playlist.append(wav_path)
            if c_idx < len(chunks) - 1:
                playlist.append(stings["pause"])

    playlist.append(stings["pause"])
    playlist.append(stings["outro"])

    total_chunks = len(jobs)

    def _run_job(job: Tuple[int, str, List[Dict[str, str]], Path]) -> None:
        idx, title, chunk, wav_path = job
        if wav_path.exists() and wav_path.stat().st_size > 1000:
            print(f"[tts] Reusing cached chunk {idx}/{total_chunks}: {wav_path.name}", flush=True)
            return
        chars = sum(len(t["text"]) for t in chunk)
        print(f"[tts] Synthesizing chunk {idx}/{total_chunks} ({title}, {chars} chars)...", flush=True)
        client = _get_client()
        _synthesize_chunk(client, chunk, wav_path)
        print(f"[tts] Completed chunk {idx}/{total_chunks}: {wav_path.name}", flush=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(_run_job, job) for job in jobs]
        for fut in concurrent.futures.as_completed(futures):
            fut.result()

    # Build ffmpeg concat list
    concat_file = work_dir / "concat.txt"
    with open(concat_file, "w", encoding="utf-8") as f:
        for p in playlist:
            safe_path = str(p.resolve()).replace("'", "'\\''")
            f.write(f"file '{safe_path}'\n")

    print(f"[audio] Mixing {len(playlist)} clips and normalizing to -16 LUFS -> {out_mp3.name}...")
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar", "44100",
            "-ac", "1",
            "-b:a", "128k",
            str(out_mp3),
        ],
        check=True,
    )

    duration = get_audio_duration_seconds(out_mp3)
    mins, secs = divmod(int(duration), 60)
    print(f"[audio] Done! {out_mp3} ({mins}m {secs:02d}s, {out_mp3.stat().st_size / 1024 / 1024:.2f} MB)")
    return duration
