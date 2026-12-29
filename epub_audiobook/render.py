"""Step 2: narrate directed scripts and build MP3 chapters and an M4B."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

from .direction import (EMOTION_DELIVERY, PACE_SPEED, PITCH_ST, VOLUME_DB, ChapterScript, Segment)
from .engines import Engine
from .textclean import chunk_text, speakable

SENTENCE_GAP_MS = 90
LEAD_IN_MS = 400


@dataclass
class NarrationOptions:
    speed: float = 1.0
    expressiveness: float = 1.0   # 0 = flat, 1 = default, up to 2 = theatrical
    multi_voice: bool = True
    pitch_shift: bool = True
    bitrate: str = "64k"
    loudness: float = -18.0       # LUFS target per chapter
    force: bool = False


def ffmpeg_ok() -> None:
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg is required. Install it (macOS: brew install ffmpeg; Ubuntu: sudo apt install ffmpeg).")


def _ffmpeg_filter(samples: np.ndarray, sr: int, af: str) -> np.ndarray:
    p = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1",
                        "-i", "pipe:0", "-af", af, "-f", "f32le", "-ar", str(sr), "-ac", "1", "pipe:1"],
                       input=samples.astype(np.float32).tobytes(), capture_output=True, check=True)
    return np.frombuffer(p.stdout, dtype=np.float32).copy()


def shape(samples: np.ndarray, sr: int, pitch_st: float, tempo: float) -> np.ndarray:
    filters = []
    if abs(pitch_st) >= 0.05:
        f = 2 ** (pitch_st / 12)
        filters += [f"asetrate={sr * f:.2f}", f"aresample={sr}", f"atempo={1 / f:.5f}"]
    if abs(tempo - 1) >= 0.01:
        filters.append(f"atempo={np.clip(tempo, 0.5, 2.0):.4f}")
    if not filters or samples.size == 0:
        return samples
    return _ffmpeg_filter(samples, sr, ",".join(filters))


def trim_silence(x: np.ndarray, sr: int, thresh_db: float = -45, keep_ms: int = 25) -> np.ndarray:
    if x.size == 0:
        return x
    thr = 10 ** (thresh_db / 20) * max(1e-6, float(np.max(np.abs(x))))
    idx = np.flatnonzero(np.abs(x) > thr)
    if idx.size == 0:
        return x[:0]
    keep = int(sr * keep_ms / 1000)
    return x[max(0, idx[0] - keep): min(x.size, idx[-1] + keep)]


def fade(x: np.ndarray, sr: int, ms: int = 6) -> np.ndarray:
    n = min(x.size // 2, int(sr * ms / 1000))
    if n > 1:
        ramp = np.linspace(0, 1, n, dtype=np.float32)
        x = x.copy()
        x[:n] *= ramp
        x[-n:] *= ramp[::-1]
    return x


def silence(sr: int, ms: int) -> np.ndarray:
    return np.zeros(int(sr * ms / 1000), dtype=np.float32)


# --------------------------------------------------------------------------
# Cast resolution
# --------------------------------------------------------------------------

def resolve_cast(cast: dict, engine: Engine, narrator_voice: str | None, multi_voice: bool) -> dict[str, str]:
    narrator = narrator_voice or cast.get("narrator", {}).get("voice") or engine.default_narrator
    if not engine.validate_voice(narrator):
        raise SystemExit(f"Voice '{narrator}' isn't available for the {engine.name} engine. "
                         f"Try one of: {', '.join(engine.female_voices[:4] + engine.male_voices[:4])}")
    resolved = {"narrator": narrator, "unknown": narrator}
    if not multi_voice:
        for name in cast.get("speakers", {}):
            resolved[name] = narrator
        return resolved
    pools = {"female": [v for v in engine.female_voices if v != narrator],
             "male": [v for v in engine.male_voices if v != narrator]}
    used = {"female": 0, "male": 0}
    flip = 0
    for name, info in cast.get("speakers", {}).items():
        voice = (info.get("voice") or "").strip()
        if voice and engine.validate_voice(voice):
            resolved[name] = voice
            continue
        if voice:
            print(f"  note: voice '{voice}' for {name} isn't a {engine.name} voice, picking one", file=sys.stderr)
        if name == "unknown":
            continue
        g = info.get("gender", "unknown")
        if g not in pools:
            g = "female" if flip % 2 else "male"
            flip += 1
        pool = pools[g] or [narrator]
        resolved[name] = pool[used[g] % len(pool)]
        used[g] += 1
    return resolved


# --------------------------------------------------------------------------
# Segment and chapter synthesis
# --------------------------------------------------------------------------

def delivery(seg: Segment, opts: NarrationOptions) -> tuple[float, float, float]:
    e = EMOTION_DELIVERY.get(seg.emotion, EMOTION_DELIVERY["neutral"])
    x = opts.expressiveness
    speed = 1 + (e["speed"] * PACE_SPEED[seg.pace] - 1) * x
    pitch = (e["pitch"] + PITCH_ST[seg.pitch]) * x
    gain = (e["gain"] + VOLUME_DB[seg.volume]) * x
    if seg.kind == "heading":
        speed *= 0.95
    if seg.kind == "thought":
        gain -= 2.0
    return float(np.clip(speed * opts.speed, 0.5, 2.0)), float(np.clip(pitch, -2.5, 2.5)), float(np.clip(gain, -9, 4))


def synth_segment(seg: Segment, engine: Engine, voice: str, opts: NarrationOptions) -> tuple[np.ndarray, int]:
    speed, pitch, gain = delivery(seg, opts)
    text = speakable(seg.text)
    if not re.search(r"\w", text):
        return np.zeros(0, dtype=np.float32), engine.sample_rate
    pieces = []
    for chunk in chunk_text(text, engine.max_chars):
        audio = engine.synth(chunk, voice, speed if engine.native_speed else 1.0, pitch, gain, seg.acting_note())
        audio = trim_silence(audio, engine.sample_rate)
        pieces += [audio, silence(engine.sample_rate, SENTENCE_GAP_MS)]
    out = np.concatenate(pieces[:-1]) if pieces else np.zeros(0, dtype=np.float32)
    sr = engine.sample_rate
    post_pitch = pitch if (opts.pitch_shift and not engine.native_pitch) else 0.0
    post_tempo = 1.0 if engine.native_speed else speed
    out = shape(out, sr, post_pitch, post_tempo)
    if not engine.native_gain:
        out = out * (10 ** (gain / 20))
    return fade(out.astype(np.float32), sr), sr


def render_chapter(script: ChapterScript, engine: Engine, cast: dict[str, str], opts: NarrationOptions,
                   limit: int | None = None) -> tuple[np.ndarray, int]:
    sr = engine.sample_rate
    parts = [silence(sr, LEAD_IN_MS)]
    segs = script.segments[:limit] if limit else script.segments
    t0 = time.time()
    for i, seg in enumerate(segs, 1):
        voice = cast.get(seg.speaker, cast["narrator"]) if seg.kind in ("dialogue", "thought") else cast["narrator"]
        audio, sr = synth_segment(seg, engine, voice, opts)
        parts += [audio, silence(sr, seg.pause_after_ms)]
        if sys.stderr.isatty():
            print(f"\r  {script.title[:40]:<40} {i}/{len(segs)} segments ({time.time() - t0:.0f}s)",
                  end="", file=sys.stderr, flush=True)
    if sys.stderr.isatty():
        print(file=sys.stderr)
    return np.concatenate(parts), sr


def loudnorm_to_flac(samples: np.ndarray, sr: int, path: Path, target: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    peak = float(np.max(np.abs(samples))) if samples.size else 0
    if peak > 0.99:
        samples = samples * (0.99 / peak)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        sf.write(tmp.name, samples, sr, subtype="FLOAT")
    try:
        # Two-pass, linear loudness normalisation keeps the whisper/shout contrast the director asked for.
        probe = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", tmp.name, "-af",
                                f"loudnorm=I={target}:TP=-1.5:LRA=20:print_format=json", "-f", "null", "-"],
                               capture_output=True, text=True, check=True)
        m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", probe.stderr)
        af = f"loudnorm=I={target}:TP=-1.5:LRA=20"
        if m:
            v = json.loads(m.group(0))
            if v.get("input_i") not in (None, "-inf"):
                af += (f":measured_I={v['input_i']}:measured_TP={v['input_tp']}:measured_LRA={v['input_lra']}"
                       f":measured_thresh={v['input_thresh']}:offset={v['target_offset']}:linear=true")
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", tmp.name,
                        "-af", af, "-ar", str(sr), "-ac", "1", "-sample_fmt", "s16", str(path)], check=True)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def safe_name(s: str) -> str:
    s = re.sub(r"[\\/:*?\"<>|]+", "", s).strip()
    return re.sub(r"\s+", " ", s)[:80] or "Chapter"


def encode_mp3(flac: Path, mp3: Path, meta: dict, track: int, total: int, title: str,
               cover: Path | None, bitrate: str) -> None:
    mp3.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(flac)]
    if cover:
        cmd += ["-i", str(cover), "-map", "0:a", "-map", "1:v", "-c:v", "copy", "-disposition:v", "attached_pic",
                "-metadata:s:v", "title=Cover", "-metadata:s:v", "comment=Cover (front)"]
    cmd += ["-c:a", "libmp3lame", "-b:a", bitrate, "-id3v2_version", "3",
            "-metadata", f"title={title}", "-metadata", f"album={meta['title']}",
            "-metadata", f"artist={meta['author']}", "-metadata", f"album_artist={meta['author']}",
            "-metadata", f"track={track}/{total}", "-metadata", "genre=Audiobook", str(mp3)]
    subprocess.run(cmd, check=True)


def build_m4b(chapters: list[tuple[str, Path]], out: Path, meta: dict, cover: Path | None, bitrate: str) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        lst = td / "list.txt"
        lines = []
        for _t, p in chapters:
            escaped = str(p.resolve()).replace("'", "'\\''")
            lines.append(f"file '{escaped}'\n")
        lst.write_text("".join(lines))
        md = [";FFMETADATA1", f"title={meta['title']}", f"artist={meta['author']}",
              f"album={meta['title']}", "genre=Audiobook"]
        start = 0
        for title, p in chapters:
            dur = int(round(sf.info(str(p)).duration * 1000))
            esc = re.sub(r"([=;#\\\n])", r"\\\1", title)
            md += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={start}", f"END={start + dur}", f"title={esc}"]
            start += dur
        (td / "meta.txt").write_text("\n".join(md) + "\n", encoding="utf-8")
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
               "-i", str(td / "meta.txt")]
        if cover:
            cmd += ["-i", str(cover), "-map", "0:a", "-map", "2:v", "-c:v", "copy", "-disposition:v:0", "attached_pic"]
        else:
            cmd += ["-map", "0:a"]
        cmd += ["-map_metadata", "1", "-map_chapters", "1", "-c:a", "aac", "-b:a", bitrate,
                "-movflags", "+faststart", "-brand", "M4B ", "-f", "mp4", str(out)]
        subprocess.run(cmd, check=True)


def chapter_key(script_path: Path, engine: Engine, cast: dict[str, str], opts: NarrationOptions) -> str:
    h = hashlib.sha256()
    h.update(script_path.read_bytes())
    h.update(json.dumps([engine.name, cast, opts.speed, opts.expressiveness, opts.pitch_shift,
                         opts.multi_voice, opts.loudness], sort_keys=True).encode())
    return h.hexdigest()[:16]


def narrate_book(out_dir: Path, engine: Engine, narrator_voice: str | None, opts: NarrationOptions,
                 chapters: set[int] | None, formats: set[str], preview: int | None = None) -> list[Path]:
    ffmpeg_ok()
    meta = json.loads((out_dir / "book.json").read_text(encoding="utf-8"))
    cast_cfg = json.loads((out_dir / "cast.json").read_text(encoding="utf-8"))
    cast = resolve_cast(cast_cfg, engine, narrator_voice, opts.multi_voice)
    (out_dir / f"cast.resolved.{engine.name}.json").write_text(json.dumps(cast, indent=2, ensure_ascii=False))
    cover = out_dir / meta["cover"] if meta.get("cover") and (out_dir / meta["cover"]).exists() else None

    script_paths = sorted((out_dir / "script").glob("*.json"))
    if not script_paths:
        raise SystemExit(f"No scripts in {out_dir / 'script'}. Run the 'direct' step first.")
    scripts = [(p, ChapterScript.load(p)) for p in script_paths]
    if chapters:
        scripts = [(p, s) for p, s in scripts if s.index in chapters]

    if preview:
        p, sc = scripts[0]
        audio, sr = render_chapter(sc, engine, cast, opts, limit=preview)
        flac = out_dir / "work" / "preview.flac"
        loudnorm_to_flac(audio, sr, flac, opts.loudness)
        mp3 = out_dir / "preview.mp3"
        encode_mp3(flac, mp3, meta, 1, 1, f"Preview: {sc.title}", cover, opts.bitrate)
        return [mp3]

    produced, done = [], []
    total = len(scripts)
    for n, (p, sc) in enumerate(scripts, 1):
        flac = out_dir / "work" / f"{sc.index:03d}.flac"
        keyf = flac.with_suffix(".key")
        key = chapter_key(p, engine, cast, opts)
        if not opts.force and flac.exists() and keyf.exists() and keyf.read_text() == key:
            print(f"[{n}/{total}] {sc.title}: already narrated, reusing")
        else:
            print(f"[{n}/{total}] {sc.title}: narrating {len(sc.segments)} segments")
            audio, sr = render_chapter(sc, engine, cast, opts)
            loudnorm_to_flac(audio, sr, flac, opts.loudness)
            keyf.write_text(key)
        done.append((sc.title, flac))
        if "mp3" in formats:
            mp3 = out_dir / "mp3" / f"{sc.index:03d} - {safe_name(sc.title)}.mp3"
            if opts.force or not mp3.exists() or mp3.stat().st_mtime < flac.stat().st_mtime:
                encode_mp3(flac, mp3, meta, n, total, sc.title, cover, opts.bitrate)
            produced.append(mp3)
    if "m4b" in formats and done:
        m4b = out_dir / f"{safe_name(meta['title'])}.m4b"
        print(f"building {m4b.name} with {len(done)} chapter markers")
        build_m4b(done, m4b, meta, cover, opts.bitrate)
        produced.append(m4b)
    return produced
