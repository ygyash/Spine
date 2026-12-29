"""Step 1, AI version: Claude reads each chapter and directs the performance.

The text itself never comes back from the model: we send numbered segments
and Claude only returns labels for them (speaker, emotion, pace, pauses, a
short acting note), so the book's words can't be changed or dropped.

Credentials come from your own environment: `ant auth login`, or the
ANTHROPIC_API_KEY variable. This module never asks for or stores a key.
"""
from __future__ import annotations

import json
import sys

from .direction import (EMOTIONS, KINDS, PACES, PITCHES, VOLUMES, ChapterScript, Segment,
                        basic_segments, heuristic_direct, validate_segment)
from .epub_reader import Chapter

DEFAULT_MODEL = "claude-opus-5-6"
BATCH = 80          # segments per request
CONTEXT = 6         # earlier segments shown again for continuity

SYSTEM = f"""You are the director of an audiobook recording. You read a novel's text,
split into numbered segments, and decide how each segment should be performed so the
narration has natural, expressive intonation that follows the story.

For every segment id you are given, return exactly one entry with:
- kind: one of {KINDS}. Keep "heading" as is. Quoted speech is "dialogue"; a character's
  unspoken inner thoughts (often italic, marked *like this*) are "thought"; the rest is "narration".
- speaker: for dialogue and thought, the character's name, spelled the same way every time
  (reuse names from the known cast). Use "narrator" for narration and headings. If you truly
  cannot tell, use "unknown".
- emotion: one of {EMOTIONS}. Read the scene, not single words: the emotion the listener should
  hear in the voice. Most narration is "neutral" or a gentle shade; save strong emotions for
  moments that earn them.
- pace: one of {PACES}. pitch: one of {PITCHES}. volume: one of {VOLUMES}.
- pause_after_ms: silence after this segment, 100-3000. About 150 between a quote and its
  dialogue tag, 500-700 at paragraph ends, 1000-1800 for scene shifts, dramatic beats or
  before a reveal.
- emphasis: up to 3 words or short phrases from the segment that deserve stress (often the
  ones marked *like this*); empty list if none.
- direction: one short acting note in plain English (under 15 words), e.g. "barely holding
  back tears" or "dry, amused understatement". Empty string if neutral.

Also list every speaker you used (except narrator and unknown) with a gender guess
(female, male or unknown) and a 3-8 word voice note (age, manner).
Do not rewrite, correct or comment on the text."""

_ENTRY = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "kind": {"type": "string", "enum": KINDS},
        "speaker": {"type": "string"},
        "emotion": {"type": "string", "enum": EMOTIONS},
        "pace": {"type": "string", "enum": PACES},
        "pitch": {"type": "string", "enum": PITCHES},
        "volume": {"type": "string", "enum": VOLUMES},
        "pause_after_ms": {"type": "integer"},
        "emphasis": {"type": "array", "items": {"type": "string"}},
        "direction": {"type": "string"},
    },
    "required": ["id", "kind", "speaker", "emotion", "pace", "pitch", "volume",
                 "pause_after_ms", "emphasis", "direction"],
    "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {
        "segments": {"type": "array", "items": _ENTRY},
        "speakers": {"type": "array", "items": {
            "type": "object",
            "properties": {"name": {"type": "string"},
                           "gender": {"type": "string", "enum": ["female", "male", "unknown"]},
                           "note": {"type": "string"}},
            "required": ["name", "gender", "note"], "additionalProperties": False}},
    },
    "required": ["segments", "speakers"],
    "additionalProperties": False,
}


class ClaudeDirector:
    def __init__(self, book_title: str, author: str, model: str = DEFAULT_MODEL,
                 effort: str = "low", client=None):
        if client is None:
            try:
                import anthropic
            except ImportError as e:  # pragma: no cover
                raise SystemExit("The Claude director needs the anthropic package: pip install 'epub-audiobook[claude]'") from e
            client = anthropic.Anthropic()  # reads `ant auth login` or ANTHROPIC_API_KEY
        self.client = client
        self.model = model
        self.effort = effort
        self.system = SYSTEM + f"\n\nThe book is \"{book_title}\" by {author}."
        self.cast: dict[str, dict] = {}   # name -> {"gender":..., "note":...}
        self.usage = {"input_tokens": 0, "output_tokens": 0}

    # -- one request ---------------------------------------------------------
    def _request(self, chapter_title: str, context: list[Segment], batch: list[Segment]) -> dict | None:
        cast_lines = "\n".join(f"- {n} ({v['gender']}): {v['note']}" for n, v in self.cast.items()) or "(none yet)"
        ctx = "\n".join(json.dumps({"id": s.id, "kind": s.kind, "speaker": s.speaker, "emotion": s.emotion,
                                    "text": s.text}, ensure_ascii=False) for s in context) or "(chapter start)"
        todo = "\n".join(json.dumps({"id": s.id, "kind": s.kind, "text": s.text}, ensure_ascii=False) for s in batch)
        user = (f"Chapter: {chapter_title}\n\nKnown cast so far:\n{cast_lines}\n\n"
                f"Already directed (context only, do not return these):\n{ctx}\n\n"
                f"Direct these {len(batch)} segments, one entry per id, in order:\n{todo}")
        for attempt in range(2):
            resp = self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=self.system,
                cache_control={"type": "ephemeral"},
                messages=[{"role": "user", "content": user}],
                output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": SCHEMA}},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
            u = getattr(resp, "usage", None)
            if u is not None:
                self.usage["input_tokens"] += getattr(u, "input_tokens", 0) or 0
                self.usage["output_tokens"] += getattr(u, "output_tokens", 0) or 0
            if resp.stop_reason == "end_turn":
                text = next((b.text for b in reversed(resp.content) if getattr(b, "type", "") == "text"), "")
                try:
                    return json.loads(text)
                except json.JSONDecodeError:
                    continue
            if resp.stop_reason == "max_tokens":
                return {"_too_long": True}
            if resp.stop_reason == "refusal":
                return None
            # schema_enforcement_failed or anything else: try once more
        return None

    def _direct_batch(self, title: str, context: list[Segment], batch: list[Segment]) -> dict[str, dict]:
        data = self._request(title, context, batch)
        if data and data.get("_too_long") and len(batch) > 1:
            half = len(batch) // 2
            first = self._direct_batch(title, context, batch[:half])
            return first | self._direct_batch(title, (context + batch[:half])[-CONTEXT:], batch[half:])
        if not data or "segments" not in data:
            return {}
        for sp in data.get("speakers", []):
            name = (sp.get("name") or "").strip()
            if name and name not in ("narrator", "unknown"):
                self.cast.setdefault(name, {"gender": sp.get("gender", "unknown"), "note": sp.get("note", "")})
        return {e["id"]: e for e in data["segments"] if isinstance(e, dict) and "id" in e}

    # -- a chapter -----------------------------------------------------------
    def direct(self, chapter: Chapter) -> ChapterScript:
        segs = basic_segments(chapter)
        fallback = {s.id: s for s in heuristic_direct(chapter).segments}
        missing = 0
        for start in range(0, len(segs), BATCH):
            batch = segs[start:start + BATCH]
            labels = self._direct_batch(chapter.title, segs[max(0, start - CONTEXT):start], batch)
            for s in batch:
                e = labels.get(s.id)
                if e is None:
                    missing += 1
                    h = fallback[s.id]
                    s.speaker, s.emotion, s.pace, s.volume = h.speaker, h.emotion, h.pace, h.volume
                    continue
                if s.kind != "heading" and e.get("kind") in KINDS and e["kind"] != "heading":
                    s.kind = e["kind"]
                for k in ("speaker", "emotion", "pace", "pitch", "volume", "pause_after_ms", "direction"):
                    if k in e:
                        setattr(s, k, e[k])
                s.emphasis = [w for w in e.get("emphasis", []) if isinstance(w, str) and w.strip("*") in s.text][:3]
                validate_segment(s)
        if missing:
            print(f"  note: {missing} segment(s) in '{chapter.title}' got offline directions "
                  f"(the model returned nothing for them)", file=sys.stderr)
        return ChapterScript(index=chapter.index, title=chapter.title, annotator=f"claude:{self.model}", segments=segs)

    def cast_hints(self) -> dict[str, dict]:
        return {n: dict(v) for n, v in self.cast.items()}


def explain_auth_error(exc: Exception) -> str:
    return ("Claude couldn't be reached with your credentials. Sign in with `ant auth login` "
            "(or set ANTHROPIC_API_KEY in your shell), then run the same command again. "
            f"Details: {exc}")


__all__ = ["ClaudeDirector", "DEFAULT_MODEL", "explain_auth_error"]
