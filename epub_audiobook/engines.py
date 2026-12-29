"""Step 2 engines: turn one directed segment into audio samples.

Every engine returns mono float32 samples at its own sample rate. Engines
that can't change pitch or speed themselves get those applied afterwards.

- kokoro : offline, free, good quality (default). Pitch and loudness are
           shaped after synthesis; speed is native.
- edge   : Microsoft Edge online voices, free, needs internet. Rate, pitch
           and volume are native.
- openai : gpt-4o-mini-tts, paid. Follows plain-English acting notes, so it
           gives the most expressive reading. Reads OPENAI_API_KEY from your
           environment.
"""
from __future__ import annotations

import asyncio
import io
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

CACHE_DIR = Path(os.environ.get("EPUB_AUDIOBOOK_MODELS", Path.home() / ".cache" / "epub-audiobook"))
KOKORO_FILES = {
    "kokoro-v1.0.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx",
    "kokoro-v1.0.int8.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.int8.onnx",
    "voices-v1.0.bin": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
}


class Engine:
    name = "base"
    sample_rate = 24000
    native_pitch = False
    native_speed = True
    native_gain = False
    max_chars = 1500
    female_voices: list[str] = []
    male_voices: list[str] = []
    default_narrator = ""

    def synth(self, text: str, voice: str, speed: float, pitch_st: float, gain_db: float, note: str) -> np.ndarray:
        raise NotImplementedError

    def validate_voice(self, voice: str) -> bool:
        return True


def decode_with_ffmpeg(data: bytes, sr: int) -> np.ndarray:
    p = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0",
                        "-f", "f32le", "-ac", "1", "-ar", str(sr), "pipe:1"],
                       input=data, capture_output=True, check=True)
    return np.frombuffer(p.stdout, dtype=np.float32).copy()


# --------------------------------------------------------------------------
class KokoroEngine(Engine):
    name = "kokoro"
    sample_rate = 24000
    native_speed = True
    max_chars = 600
    # en-us voices from the Kokoro v1.0 voice pack. The first female voice is the narrator default.
    female_voices = ["af_heart", "af_bella", "af_nicole", "af_sarah", "af_nova", "af_sky", "af_kore", "bf_emma", "bf_isabella"]
    male_voices = ["am_michael", "am_fenrir", "am_puck", "am_adam", "am_eric", "am_liam", "am_onyx", "bm_george", "bm_fable"]
    default_narrator = "af_heart"
    LANGS = {"a": "en-us", "b": "en-gb", "e": "es", "f": "fr-fr", "h": "hi", "i": "it",
             "j": "ja", "p": "pt-br", "z": "cmn"}

    def __init__(self, model_dir: Path | None = None, quality: str = "full"):
        try:
            from kokoro_onnx import Kokoro
        except ImportError as e:  # pragma: no cover
            raise SystemExit("Kokoro needs: pip install 'epub-audiobook[kokoro]'") from e
        model_dir = Path(model_dir or CACHE_DIR)
        wanted = "kokoro-v1.0.int8.onnx" if quality == "int8" else "kokoro-v1.0.onnx"
        other = "kokoro-v1.0.onnx" if quality == "int8" else "kokoro-v1.0.int8.onnx"
        model = model_dir / wanted
        if not model.exists() and (model_dir / other).exists():
            print(f"note: {wanted} not found, using {other}", file=sys.stderr)
            model = model_dir / other
        voices = model_dir / "voices-v1.0.bin"
        if not model.exists() or not voices.exists():
            raise SystemExit(f"Kokoro model files not found in {model_dir}. Run: epub-audiobook fetch-models")
        self.k = Kokoro(str(model), str(voices))
        self._voices = set(self.k.get_voices())

    def validate_voice(self, voice: str) -> bool:
        return voice in self._voices

    def synth(self, text, voice, speed, pitch_st, gain_db, note):
        lang = self.LANGS.get(voice[:1], "en-us")
        samples, sr = self.k.create(text, voice=voice, speed=float(np.clip(speed, 0.5, 2.0)), lang=lang)
        self.sample_rate = sr
        return np.asarray(samples, dtype=np.float32)


# --------------------------------------------------------------------------
class EdgeEngine(Engine):
    name = "edge"
    sample_rate = 24000
    native_pitch = True
    native_gain = True
    native_speed = True
    max_chars = 2500
    female_voices = ["en-US-AvaNeural", "en-US-EmmaNeural", "en-US-JennyNeural", "en-US-AriaNeural",
                     "en-GB-SoniaNeural", "en-US-MichelleNeural", "en-IN-NeerjaNeural"]
    male_voices = ["en-US-AndrewNeural", "en-US-BrianNeural", "en-US-GuyNeural", "en-US-ChristopherNeural",
                   "en-GB-RyanNeural", "en-US-EricNeural", "en-IN-PrabhatNeural"]
    default_narrator = "en-US-AndrewNeural"

    def __init__(self):
        try:
            import edge_tts  # noqa: F401
        except ImportError as e:  # pragma: no cover
            raise SystemExit("Edge voices need: pip install 'epub-audiobook[edge]'") from e

    def synth(self, text, voice, speed, pitch_st, gain_db, note):
        import edge_tts
        rate = f"{round((speed - 1) * 100):+d}%"
        pitch = f"{round(pitch_st * 6):+d}Hz"           # roughly 6 Hz per semitone for speech
        volume = f"{int(np.clip(round((10 ** (gain_db / 20) - 1) * 100), -90, 100)):+d}%"

        async def run():
            buf = io.BytesIO()
            comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, volume=volume)
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    buf.write(chunk["data"])
            return buf.getvalue()

        data = asyncio.run(run())
        return decode_with_ffmpeg(data, self.sample_rate)


# --------------------------------------------------------------------------
class OpenAIEngine(Engine):
    name = "openai"
    sample_rate = 24000
    native_pitch = True     # handled through the acting note
    native_speed = False
    max_chars = 3500
    female_voices = ["coral", "nova", "shimmer", "sage"]
    male_voices = ["ash", "onyx", "echo", "verse", "ballad"]
    default_narrator = "fable"

    def __init__(self, model: str = "gpt-4o-mini-tts"):
        try:
            from openai import OpenAI
        except ImportError as e:  # pragma: no cover
            raise SystemExit("The OpenAI engine needs: pip install 'epub-audiobook[openai]'") from e
        if not os.environ.get("OPENAI_API_KEY"):
            raise SystemExit("Set OPENAI_API_KEY in your shell to use the OpenAI engine.")
        self.client = OpenAI()
        self.model = model

    def synth(self, text, voice, speed, pitch_st, gain_db, note):
        resp = self.client.audio.speech.create(model=self.model, voice=voice, input=text,
                                               instructions=note, response_format="wav")
        return decode_with_ffmpeg(resp.read(), self.sample_rate)


def get_engine(name: str, **kw) -> Engine:
    if name == "kokoro":
        return KokoroEngine(model_dir=kw.get("model_dir"), quality=kw.get("quality", "full"))
    if name == "edge":
        return EdgeEngine()
    if name == "openai":
        return OpenAIEngine(model=kw.get("openai_model") or "gpt-4o-mini-tts")
    raise SystemExit(f"Unknown engine '{name}'. Choose kokoro, edge or openai.")


def fetch_models(dest: Path | None = None, quality: str = "full") -> Path:
    import urllib.request
    dest = Path(dest or CACHE_DIR)
    dest.mkdir(parents=True, exist_ok=True)
    wanted = ["voices-v1.0.bin", "kokoro-v1.0.int8.onnx" if quality == "int8" else "kokoro-v1.0.onnx"]
    for fname in wanted:
        target = dest / fname
        if target.exists() and target.stat().st_size > 1_000_000:
            print(f"have {target}")
            continue
        print(f"downloading {fname} ...")
        tmp = target.with_suffix(target.suffix + ".part")
        urllib.request.urlretrieve(KOKORO_FILES[fname], tmp)
        tmp.rename(target)
    print(f"Kokoro model files are in {dest}")
    return dest
