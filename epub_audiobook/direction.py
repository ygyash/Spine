"""Step 1: turn chapters into a narration script with delivery directions.

A script is a list of segments. Each segment is one stretch of text read by
one voice in one way: who reads it, the emotion, pace, pitch, loudness, the
pause after it, and a short free-text acting note. Scripts are plain JSON so
you can edit them before narrating.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .epub_reader import Book, Chapter

EMOTIONS = [
    "neutral", "warm", "happy", "excited", "playful", "wonder", "sad", "solemn",
    "tense", "fearful", "angry", "urgent", "hesitant", "whisper",
]
KINDS = ["narration", "dialogue", "thought", "heading"]
PACES = ["slow", "normal", "fast"]
PITCHES = ["low", "normal", "high"]
VOLUMES = ["soft", "normal", "loud"]

# How each emotion changes delivery for engines that only take numbers.
# speed is a multiplier, pitch is in semitones, gain in dB.
EMOTION_DELIVERY = {
    "neutral":  dict(speed=1.00, pitch=0.0,  gain=0.0),
    "warm":     dict(speed=0.97, pitch=-0.3, gain=0.0),
    "happy":    dict(speed=1.04, pitch=0.7,  gain=0.5),
    "excited":  dict(speed=1.10, pitch=1.2,  gain=1.5),
    "playful":  dict(speed=1.05, pitch=0.8,  gain=0.0),
    "wonder":   dict(speed=0.94, pitch=0.5,  gain=-0.5),
    "sad":      dict(speed=0.88, pitch=-0.9, gain=-2.0),
    "solemn":   dict(speed=0.90, pitch=-1.2, gain=-1.0),
    "tense":    dict(speed=1.04, pitch=0.3,  gain=0.0),
    "fearful":  dict(speed=1.08, pitch=0.9,  gain=-1.0),
    "angry":    dict(speed=1.06, pitch=0.4,  gain=2.5),
    "urgent":   dict(speed=1.12, pitch=0.5,  gain=1.0),
    "hesitant": dict(speed=0.90, pitch=-0.2, gain=-1.0),
    "whisper":  dict(speed=0.92, pitch=-0.4, gain=-6.0),
}
PACE_SPEED = {"slow": 0.92, "normal": 1.0, "fast": 1.08}
PITCH_ST = {"low": -1.0, "normal": 0.0, "high": 1.0}
VOLUME_DB = {"soft": -3.0, "normal": 0.0, "loud": 2.0}

PAUSE_INLINE_MS = 150      # between a quote and its "she said"
PAUSE_PARAGRAPH_MS = 550
PAUSE_HEADING_MS = 1200
PAUSE_SCENE_MS = 1600


@dataclass
class Segment:
    id: str
    text: str
    kind: str = "narration"
    speaker: str = "narrator"
    emotion: str = "neutral"
    pace: str = "normal"
    pitch: str = "normal"
    volume: str = "normal"
    pause_after_ms: int = PAUSE_PARAGRAPH_MS
    emphasis: list[str] = field(default_factory=list)
    direction: str = ""

    def acting_note(self) -> str:
        """Plain-English direction for engines that take instructions."""
        bits = []
        who = "the narrator" if self.speaker in ("narrator", "", None) else self.speaker
        if self.kind == "dialogue":
            bits.append(f"Voice {who} speaking aloud")
        elif self.kind == "thought":
            bits.append(f"Voice {who}'s inner thoughts, intimate and close")
        elif self.kind == "heading":
            bits.append("Announce this chapter title clearly, with gravity")
        else:
            bits.append("Narrate")
        if self.emotion != "neutral":
            bits.append(f"with a {self.emotion} tone")
        if self.pace != "normal":
            bits.append(f"at a {self.pace} pace")
        if self.pitch != "normal":
            bits.append(f"in a {self.pitch}er register" if self.pitch == "low" else "in a higher register")
        if self.volume != "normal":
            bits.append("softly" if self.volume == "soft" else "with projection")
        note = " ".join(bits) + "."
        if self.emphasis:
            note += " Stress: " + ", ".join(self.emphasis) + "."
        if self.direction:
            note += " " + self.direction.rstrip(".") + "."
        return note


@dataclass
class ChapterScript:
    index: int
    title: str
    annotator: str
    segments: list[Segment]

    def to_json(self) -> str:
        return json.dumps({"index": self.index, "title": self.title, "annotator": self.annotator,
                           "segments": [asdict(s) for s in self.segments]}, indent=1, ensure_ascii=False)

    @classmethod
    def load(cls, path: Path) -> "ChapterScript":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        segs = [Segment(**{k: v for k, v in s.items() if k in Segment.__dataclass_fields__}) for s in d["segments"]]
        for s in segs:
            validate_segment(s)
        return cls(index=d["index"], title=d["title"], annotator=d.get("annotator", "?"), segments=segs)


def validate_segment(s: Segment) -> None:
    """Coerce unknown labels to safe defaults, so a hand edit can't break narration."""
    if s.kind not in KINDS:
        s.kind = "narration"
    if s.emotion not in EMOTIONS:
        s.emotion = "neutral"
    if s.pace not in PACES:
        s.pace = "normal"
    if s.pitch not in PITCHES:
        s.pitch = "normal"
    if s.volume not in VOLUMES:
        s.volume = "normal"
    try:
        s.pause_after_ms = max(0, min(5000, int(s.pause_after_ms)))
    except (TypeError, ValueError):
        s.pause_after_ms = PAUSE_PARAGRAPH_MS
    s.speaker = (s.speaker or "narrator").strip() or "narrator"
    if s.kind in ("narration", "heading"):
        s.speaker = "narrator"


# --------------------------------------------------------------------------
# Splitting paragraphs into narration and dialogue spans
# --------------------------------------------------------------------------

_QUOTE_RE = re.compile(r"“[^”]*(?:”|$)|\"[^\"]*(?:\"|$)")


def split_paragraph(text: str) -> list[tuple[str, str]]:
    """Return [(kind, text)] with kind 'narration' or 'dialogue'."""
    spans, pos = [], 0
    for m in _QUOTE_RE.finditer(text):
        if m.start() > pos:
            spans.append(("narration", text[pos:m.start()]))
        spans.append(("dialogue", m.group(0)))
        pos = m.end()
    if pos < len(text):
        spans.append(("narration", text[pos:]))
    out = []
    for kind, t in spans:
        t = t.strip()
        if not t or not re.search(r"\w", t):
            continue
        out.append((kind, t))
    return out


_THOUGHT_VERB = re.compile(r"\b(thought|wondered|reali[sz]ed|told (?:her|him|them)sel(?:f|ves)|mused)\b", re.I)
_ITALIC_RE = re.compile(r"\*[^*]+\*")


def _split_thoughts(spans: list[tuple[str, str]]) -> list[tuple[str, str]]:
    out = []
    for kind, t in spans:
        if kind != "narration":
            out.append((kind, t))
            continue
        pos = 0
        for m in _ITALIC_RE.finditer(t):
            if t[pos:m.start()].strip(" ,"):
                out.append(("narration", t[pos:m.start()].strip()))
            out.append(("thought", m.group(0).strip("*").strip()))
            pos = m.end()
        if t[pos:].strip(" ,"):
            out.append(("narration", t[pos:].strip()))
    return out


def basic_segments(chapter: Chapter) -> list[Segment]:
    """Split a chapter into segments with structure only (no emotion yet)."""
    segs: list[Segment] = []
    n = 0

    def add(**kw):
        nonlocal n
        n += 1
        segs.append(Segment(id=f"c{chapter.index}-s{n}", **kw))

    for b in chapter.blocks:
        if b.kind == "break":
            if segs:
                segs[-1].pause_after_ms = max(segs[-1].pause_after_ms, PAUSE_SCENE_MS)
            continue
        if b.kind == "heading":
            add(text=b.text, kind="heading", pace="slow", pause_after_ms=PAUSE_HEADING_MS)
            continue
        stripped = b.text.strip()
        if stripped.startswith("*") and stripped.endswith("*") and stripped.count("*") == 2:
            add(text=stripped.strip("*").strip(), kind="thought", volume="soft")
            continue
        spans = split_paragraph(b.text)
        if _THOUGHT_VERB.search(b.text) and "*" in b.text:
            spans = _split_thoughts(spans)
        for i, (kind, t) in enumerate(spans):
            last = i == len(spans) - 1
            add(text=t, kind=kind, speaker="narrator" if kind == "narration" else "unknown",
                volume="soft" if kind == "thought" else "normal",
                pause_after_ms=PAUSE_PARAGRAPH_MS if last else PAUSE_INLINE_MS,
                emphasis=re.findall(r"\*([^*]{1,40})\*", t))
    return segs


# --------------------------------------------------------------------------
# Heuristic (offline) director
# --------------------------------------------------------------------------

SPEECH_VERBS = {
    "said": None, "says": None, "asked": None, "replied": None, "answered": None, "added": None,
    "continued": None, "began": None, "told": None, "called": "urgent", "explained": None,
    "whispered": "whisper", "murmured": "whisper", "breathed": "whisper", "muttered": "hesitant",
    "shouted": "angry", "yelled": "angry", "roared": "angry", "snapped": "angry", "growled": "angry",
    "barked": "angry", "screamed": "fearful", "shrieked": "fearful", "cried": "excited",
    "exclaimed": "excited", "laughed": "happy", "chuckled": "playful", "giggled": "playful",
    "teased": "playful", "joked": "playful", "sobbed": "sad", "wept": "sad", "sighed": "sad",
    "pleaded": "urgent", "begged": "urgent", "hissed": "tense", "stammered": "hesitant",
    "stuttered": "hesitant", "faltered": "hesitant", "gasped": "fearful", "announced": None,
    "declared": None, "demanded": "angry", "insisted": "urgent", "warned": "tense",
}
_VERBS = "|".join(SPEECH_VERBS)
_NAME = r"((?:Mr\.|Mrs\.|Ms\.|Dr\.|Miss|Sir|Lady|Lord|Captain|Aunt|Uncle)?\s?[A-Z][a-z'’]+(?:\s[A-Z][a-z'’]+)?|he|she|they|I)"
_ATTR_AFTER = [re.compile(rf"^\W*(?:{_VERBS})\s+{_NAME}\b"), re.compile(rf"^\W*{_NAME}\s+(?:\w+ly\s+)?(?:{_VERBS})\b")]
_ATTR_BEFORE = [re.compile(rf"\b{_NAME}\s+(?:\w+ly\s+)?(?:{_VERBS})\b[^.!?]*[,:]?\s*$"),
                re.compile(rf"\b(?:{_VERBS})\s+{_NAME}\b[^.!?]*[,:]?\s*$")]
_VERB_RE = re.compile(rf"\b({_VERBS})\b", re.I)
_NOT_NAMES = {"The", "A", "An", "But", "And", "Then", "When", "Now", "So", "Yes", "No", "Oh", "Well", "It", "This", "That"}

NARRATION_LEXICON = {
    "sad": "grief tears wept mourn funeral grave lonely sorrow weep sobbing died death dead loss lost alone".split(),
    "tense": "blood dark shadow scream knife danger silence crept trembling crept footsteps gun threat cold".split(),
    "fearful": "terror afraid fear panic horror dread fled".split(),
    "warm": "smile smiled gentle kind warm love loved home embrace hugged tender".split(),
    "happy": "laughed laughter joy delight cheerful bright celebrated".split(),
    "wonder": "marvel wonder vast glittering magnificent stars astonished awe".split(),
    "solemn": "solemn ancient silent prayer bowed".split(),
}
_LEX = {w: emo for emo, words in NARRATION_LEXICON.items() for w in words}


def _find_speaker(text: str, patterns) -> tuple[str | None, str | None]:
    for pat in patterns:
        m = pat.search(text)
        if m:
            name = m.group(1).strip()
            if name in _NOT_NAMES:
                continue
            verb = _VERB_RE.search(m.group(0))
            emo = SPEECH_VERBS.get(verb.group(1).lower()) if verb else None
            if name.lower() in ("he", "she", "they", "i"):
                name = {"he": "unknown man", "she": "unknown woman", "they": "unknown", "i": "narrator-character"}[name.lower()]
            return name, emo
    return None, None


def _narration_emotion(text: str) -> str:
    counts: dict[str, int] = {}
    for w in re.findall(r"[a-z]+", text.lower()):
        if w in _LEX:
            counts[_LEX[w]] = counts.get(_LEX[w], 0) + 1
    if not counts:
        return "neutral"
    emo, c = max(counts.items(), key=lambda kv: kv[1])
    words = max(1, len(text.split()))
    return emo if c >= 2 or (c == 1 and words < 25) else "neutral"


_PRON = {"she": "female", "her": "female", "herself": "female", "he": "male", "his": "male",
         "him": "male", "himself": "male"}
_CAP = re.compile(r"\b([A-Z][a-z'’]{2,})\b")


def attributed_names(chapters: list[Chapter]) -> set[str]:
    """Names that appear next to a speech verb ("said Mira", "Tomas replied") anywhere in the book."""
    pats = [re.compile(rf"\b(?:{_VERBS})\s+{_NAME}\b"), re.compile(rf"\b{_NAME}\s+(?:\w+ly\s+)?(?:{_VERBS})\b")]
    names: set[str] = set()
    for ch in chapters:
        for b in ch.blocks:
            for pat in pats:
                for m in pat.finditer(b.text):
                    n = m.group(1).strip()
                    if n and n[0].isupper() and n not in _NOT_NAMES and n.lower() not in ("he", "she", "they", "i"):
                        names.add(n)
    return names


def guess_genders(chapters: list[Chapter]) -> dict[str, str]:
    """Guess speakers' genders from pronouns that follow their name in the same sentence."""
    from .textclean import split_sentences
    speakers = attributed_names(chapters)
    votes: dict[str, dict[str, int]] = {}
    for ch in chapters:
        for b in ch.blocks:
            if b.kind != "paragraph":
                continue
            for sent in split_sentences(re.sub(r"“[^”]*”|\"[^\"]*\"", " ", b.text)):
                names = [n for n in _CAP.findall(sent) if n in speakers]
                if len(set(names)) != 1:
                    continue
                pron = [_PRON[w] for w in re.findall(r"[a-z]+", sent.lower()) if w in _PRON]
                if pron:
                    v = votes.setdefault(names[0], {"female": 0, "male": 0})
                    for g in pron:
                        v[g] += 1
    out = {}
    for name, v in votes.items():
        f, m = v["female"], v["male"]
        if max(f, m) >= 1 and max(f, m) >= 2 * min(f, m):
            out[name] = "female" if f > m else "male"
    return out


def _same_paragraph_before(segs: list[Segment], i: int):
    j = i - 1
    while j >= 0 and segs[j].pause_after_ms == PAUSE_INLINE_MS:
        yield segs[j]
        j -= 1


def heuristic_direct(chapter: Chapter, genders: dict[str, str] | None = None) -> ChapterScript:
    genders = genders if genders is not None else guess_genders([chapter])
    segs = basic_segments(chapter)
    turns: list[str] = []          # speakers of recent dialogue paragraphs, in order
    last_by_gender: dict[str, str] = {}
    mentioned: list[str] = []      # names seen recently in narration
    for i, s in enumerate(segs):
        if s.kind in ("narration", "heading"):
            if s.kind == "narration":
                s.emotion = _narration_emotion(s.text)
                if "..." in s.text:
                    s.pace = "slow"
            mentioned += [n for n in _CAP.findall(s.text) if n in genders]
            mentioned = mentioned[-6:]
            continue
        if s.kind == "thought":
            prev = segs[i - 1] if i > 0 else None
            nxt = segs[i + 1] if i + 1 < len(segs) else None
            near = " ".join(x.text for x in (nxt, prev) if x is not None and x.kind == "narration")
            names = [n for n in _CAP.findall(near) if n in genders or n in turns]
            s.speaker = names[0] if names else (mentioned[-1] if mentioned else "narrator")
            continue
        same_par_next = s.pause_after_ms == PAUSE_INLINE_MS
        after = segs[i + 1].text if same_par_next and i + 1 < len(segs) and segs[i + 1].kind == "narration" else ""
        before = segs[i - 1].text if i > 0 and segs[i - 1].kind == "narration" and segs[i - 1].pause_after_ms == PAUSE_INLINE_MS else ""
        name, verb_emo = _find_speaker(after[:80], _ATTR_AFTER)
        if not name:
            name, verb_emo = _find_speaker(before[-80:], _ATTR_BEFORE)
        if not name:
            prev_q = next((x for x in _same_paragraph_before(segs, i) if x.kind == "dialogue"), None)
            if prev_q is not None:
                name = prev_q.speaker  # the quote continues after "she said,"
        starts_paragraph = i == 0 or segs[i - 1].pause_after_ms != PAUSE_INLINE_MS
        if not name and starts_paragraph and len(turns) >= 2 and turns[-1] != turns[-2]:
            name = turns[-2]  # two people taking turns
        if name in ("unknown woman", "unknown man"):
            g = "female" if name == "unknown woman" else "male"
            cand = last_by_gender.get(g) or next((m for m in reversed(mentioned) if genders.get(m) == g), None)
            if cand:
                name = cand
        s.speaker = name or "unknown"
        if s.speaker != "unknown":
            if genders.get(s.speaker):
                last_by_gender[genders[s.speaker]] = s.speaker
            if starts_paragraph or not turns or turns[-1] != s.speaker:
                if not turns or turns[-1] != s.speaker:
                    turns.append(s.speaker)
        body = s.text.strip("“”\" ")
        if verb_emo:
            s.emotion = verb_emo
        elif body.endswith("!"):
            s.emotion = "excited"
        elif body.endswith(("...", "…")) or body.count("—") >= 2:
            s.emotion = "hesitant"
        elif body.isupper() and len(body) > 3:
            s.emotion, s.volume = "angry", "loud"
        if s.emotion == "whisper":
            s.volume = "soft"
    return ChapterScript(index=chapter.index, title=chapter.title, annotator="heuristic", segments=segs)


def flat_direct(chapter: Chapter) -> ChapterScript:
    """No direction at all: one voice, neutral delivery, structure kept."""
    segs = basic_segments(chapter)
    for s in segs:
        if s.kind == "dialogue":
            s.kind, s.speaker = "narration", "narrator"
    return ChapterScript(index=chapter.index, title=chapter.title, annotator="none", segments=segs)


# --------------------------------------------------------------------------
# Cast (speaker -> voice) file
# --------------------------------------------------------------------------

def build_cast(scripts: list[ChapterScript], hints: dict[str, dict] | None = None) -> dict:
    hints = hints or {}
    counts: dict[str, int] = {}
    for sc in scripts:
        for s in sc.segments:
            if s.kind in ("dialogue", "thought") and s.speaker != "narrator":
                counts[s.speaker] = counts.get(s.speaker, 0) + 1
    speakers = {}
    for name, c in sorted(counts.items(), key=lambda kv: -kv[1]):
        h = hints.get(name, {})
        gender = h.get("gender")
        if not gender:
            gender = "female" if name == "unknown woman" else "male" if name == "unknown man" else "unknown"
        speakers[name] = {"lines": c, "gender": gender, "voice": h.get("voice", ""), "note": h.get("note", "")}
    return {
        "_help": ("Edit 'voice' to pick a voice for a speaker (engine-specific name, e.g. am_adam for kokoro). "
                  "Leave it empty to auto-assign by gender. 'narrator' reads narration and headings."),
        "narrator": {"voice": ""},
        "speakers": speakers,
    }


def write_scripts(out_dir: Path, book: Book, scripts: list[ChapterScript], cast: dict) -> None:
    sdir = out_dir / "script"
    sdir.mkdir(parents=True, exist_ok=True)
    for sc in scripts:
        (sdir / f"{sc.index:03d}.json").write_text(sc.to_json(), encoding="utf-8")
    cast_path = out_dir / "cast.json"
    if cast_path.exists():  # keep voices the user already picked
        old = json.loads(cast_path.read_text(encoding="utf-8"))
        if old.get("narrator", {}).get("voice"):
            cast["narrator"]["voice"] = old["narrator"]["voice"]
        for name, info in old.get("speakers", {}).items():
            if name in cast["speakers"] and info.get("voice"):
                cast["speakers"][name]["voice"] = info["voice"]
    cast_path.write_text(json.dumps(cast, indent=2, ensure_ascii=False), encoding="utf-8")
    meta = {"title": book.title, "author": book.author, "language": book.language,
            "chapters": [{"index": c.index, "title": c.title, "words": c.word_count} for c in book.chapters],
            "cover": f"cover.{book.cover_ext}" if book.cover else None}
    (out_dir / "book.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    if book.cover:
        (out_dir / f"cover.{book.cover_ext}").write_bytes(book.cover)


def load_scripts(out_dir: Path) -> list[ChapterScript]:
    return [ChapterScript.load(p) for p in sorted((out_dir / "script").glob("*.json"))]
