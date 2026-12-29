"""Offline tests: run with `pytest -q` from the repo folder. No network, keys or TTS models needed."""
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from make_sample_epub import make  # noqa: E402

from epub_audiobook.direction import (ChapterScript, build_cast, guess_genders, heuristic_direct,  # noqa: E402
                                      write_scripts)
from epub_audiobook.epub_reader import read_epub  # noqa: E402
from epub_audiobook.engines import Engine  # noqa: E402
from epub_audiobook.render import NarrationOptions, narrate_book  # noqa: E402
from epub_audiobook.textclean import chunk_text, normalize_heading  # noqa: E402


@pytest.fixture(scope="module")
def book(tmp_path_factory):
    p = tmp_path_factory.mktemp("epub") / "sample.epub"
    make(str(p))
    return read_epub(str(p))


def test_reader_splits_anchored_chapters_and_skips_front_matter(book):
    assert [c.title for c in book.chapters] == ["Chapter 1. The Lighthouse", "Chapter 2. The Signal", "Chapter 3"]
    assert book.cover is not None
    text = " ".join(b.text for c in book.chapters for b in c.blocks)
    assert "Copyright" not in text and "thirty years" not in text   # copyright page and notes skipped
    assert "mattered.1" not in text and "mattered." in text          # footnote marker removed
    assert any(b.kind == "break" for b in book.chapters[2].blocks)   # scene break kept


def test_heuristic_speakers_and_emotions(book):
    genders = guess_genders(book.chapters)
    assert genders == {"Mira": "female", "Tomas": "male"}
    sc = [heuristic_direct(c, genders) for c in book.chapters]
    lines = [(s.speaker, s.emotion, s.text) for x in sc for s in x.segments if s.kind == "dialogue"]
    by_text = {t: (sp, e) for sp, e, t in lines}
    assert by_text["“Do you hear that?”"] == ("Mira", "whisper")
    assert by_text["“Mira! Come down at once!”"][0] == "Tomas"
    assert by_text["“The flare is wet...”"] == ("Tomas", "hesitant")
    assert by_text["“Then we dry it!”"] == ("Mira", "excited")
    assert any(s.kind == "thought" and s.speaker == "Mira" for s in sc[2].segments)


def test_text_helpers():
    assert normalize_heading("CHAPTER XIV. THE END") == "Chapter 14. The End"
    long = "One sentence here. " * 100
    assert all(len(c) <= 200 for c in chunk_text(long, 200))


class FakeClaude:
    """Stands in for anthropic.Anthropic(): returns labels for every id it is sent."""

    def __init__(self):
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.calls.append(kw)
        user = kw["messages"][0]["content"]
        todo = user.split("in order:\n", 1)[1]
        segs = []
        for line in todo.splitlines():
            d = json.loads(line)
            segs.append({"id": d["id"], "kind": d["kind"], "speaker": "Mira" if d["kind"] == "dialogue" else "narrator",
                         "emotion": "tense", "pace": "slow", "pitch": "low", "volume": "soft",
                         "pause_after_ms": 99999, "emphasis": ["not in text"], "direction": "quiet dread"})
        body = json.dumps({"segments": segs, "speakers": [{"name": "Mira", "gender": "female", "note": "young keeper"}]})
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=body)],
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5))


def test_claude_director_merges_labels_without_touching_text(book):
    from epub_audiobook.claude_director import ClaudeDirector
    fake = FakeClaude()
    d = ClaudeDirector("T", "A", client=fake)
    ch = book.chapters[0]
    sc = d.direct(ch)
    ref = heuristic_direct(ch)
    assert [s.text for s in sc.segments] == [s.text for s in ref.segments]   # words unchanged
    s = next(x for x in sc.segments if x.kind == "dialogue")
    assert (s.speaker, s.emotion, s.pace, s.direction) == ("Mira", "tense", "slow", "quiet dread")
    assert s.pause_after_ms == 5000 and s.emphasis == []                     # clamped and filtered
    req = fake.calls[0]
    assert req["fallbacks"] == "default" and req["output_config"]["format"]["type"] == "json_schema"
    assert d.cast_hints()["Mira"]["gender"] == "female"


def test_claude_request_is_accepted_by_the_sdk(book):
    """Build a real SDK request against a mock transport (no network, dummy credential) to check the shape."""
    anthropic = pytest.importorskip("anthropic")
    try:
        import httpx2 as httpx
    except ImportError:
        import httpx
    from epub_audiobook.claude_director import ClaudeDirector
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        seen["beta"] = request.headers.get("anthropic-beta")
        ids = [json.loads(l)["id"] for l in seen["body"]["messages"][0]["content"].split("in order:\n", 1)[1].splitlines()]
        out = {"segments": [{"id": i, "kind": "narration", "speaker": "narrator", "emotion": "neutral", "pace": "normal",
                             "pitch": "normal", "volume": "normal", "pause_after_ms": 500, "emphasis": [],
                             "direction": ""} for i in ids], "speakers": []}
        return httpx.Response(200, json={"id": "msg_1", "type": "message", "role": "assistant", "model": "m",
                                         "stop_reason": "end_turn", "stop_sequence": None,
                                         "content": [{"type": "text", "text": json.dumps(out)}],
                                         "usage": {"input_tokens": 1, "output_tokens": 1}})

    client = anthropic.Anthropic(api_key="test-not-a-key", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    sc = ClaudeDirector("T", "A", client=client).direct(book.chapters[1])
    assert len(sc.segments) > 5
    assert seen["body"]["model"] == "claude-opus-5-6"
    assert "server-side-fallback-2026-07-01" in seen["beta"]
    assert seen["body"]["output_config"]["effort"] == "low"


class SineEngine(Engine):
    name = "sine"
    sample_rate = 16000
    female_voices = ["f1", "f2"]
    male_voices = ["m1"]
    default_narrator = "n"

    def synth(self, text, voice, speed, pitch_st, gain_db, note):
        t = np.arange(int(self.sample_rate * min(1.0, 0.02 * len(text)) / speed)) / self.sample_rate
        return (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def test_narrate_builds_mp3_and_m4b_with_chapters(book, tmp_path):
    genders = guess_genders(book.chapters)
    scripts = [heuristic_direct(c, genders) for c in book.chapters]
    write_scripts(tmp_path, book, scripts, build_cast(scripts, {n: {"gender": g} for n, g in genders.items()}))
    files = narrate_book(tmp_path, SineEngine(), None, NarrationOptions(), None, {"mp3", "m4b"})
    assert len([f for f in files if f.suffix == ".mp3"]) == 3
    m4b = next(f for f in files if f.suffix == ".m4b")
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", str(m4b)],
                                      capture_output=True, text=True, check=True).stdout)
    assert [c["tags"]["title"] for c in probe["chapters"]] == [s.title for s in scripts]
    cast = json.loads((tmp_path / "cast.resolved.sine.json").read_text())
    assert cast["Mira"] in ("f1", "f2") and cast["Tomas"] == "m1"
    # second run reuses chapters
    again = narrate_book(tmp_path, SineEngine(), None, NarrationOptions(), {1}, {"mp3"})
    assert len(again) == 1
    # a hand-edited script with a bad label still loads
    p = tmp_path / "script" / "001.json"
    d = json.loads(p.read_text())
    d["segments"][1]["emotion"] = "grumpy"
    p.write_text(json.dumps(d))
    assert ChapterScript.load(p).segments[1].emotion == "neutral"
