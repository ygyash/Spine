"""Text cleanup helpers so narration reads naturally."""
from __future__ import annotations

import re
import unicodedata

_WS = re.compile(r"\s+")
_ROMAN = re.compile(r"\b(?=[MDCLXVI]+\b)M{0,4}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})\b")
_HEADING_NUM = re.compile(r"^(chapter|book|part|volume|section|letter|canto)\s+([MDCLXVI]+)\b", re.I)
_URL = re.compile(r"https?://\S+|www\.\S+")
_BRACKET_REF = re.compile(r"\[(\d{1,3}|[a-z])\]")

REPLACEMENTS = {
    "\u00ad": "",      # soft hyphen
    "\u200b": "",      # zero-width space
    "\ufeff": "",
    "\u00a0": " ",
    "&": " and ",
    "…": "...",
    "\u2009": " ",
    "\u202f": " ",
}


def roman_to_int(s: str) -> int:
    vals = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
    total, prev = 0, 0
    for ch in reversed(s.upper()):
        v = vals[ch]
        total += -v if v < prev else v
        prev = max(prev, v)
    return total


def clean_block(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    for a, b in REPLACEMENTS.items():
        text = text.replace(a, b)
    text = _URL.sub("", text)
    text = _BRACKET_REF.sub("", text)
    text = _WS.sub(" ", text).strip()
    text = re.sub(r"\*\s*\*", "", text)           # empty italics
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)  # space before punctuation
    return text


def normalize_heading(text: str) -> str:
    text = clean_block(text).replace("*", "").strip()
    if text.isupper() and len(text) > 3:
        text = re.sub(r"\b([A-Z])([A-Z'’]+)\b", lambda m: m.group(1) + m.group(2).lower()
                      if not _ROMAN.fullmatch(m.group(0)) else m.group(0), text)
    m = _HEADING_NUM.match(text)
    if m:
        word, roman = m.group(1), m.group(2)
        try:
            n = roman_to_int(roman)
            text = f"{word.capitalize()} {n}" + text[m.end():]
        except KeyError:
            pass
    elif _ROMAN.fullmatch(text.strip(". ")) and text.strip(". "):
        text = f"Chapter {roman_to_int(text.strip('. '))}"
    return text.strip(" .")


_ABBREV = r"(?<!\bMr)(?<!\bMrs)(?<!\bMs)(?<!\bDr)(?<!\bSt)(?<!\bJr)(?<!\bSr)(?<!\bProf)(?<!\bvs)(?<!\be\.g)(?<!\bi\.e)"
_SENT_END = re.compile(_ABBREV + r"([.!?]+[\"'”’)]*)\s+(?=[\"'“‘(]?[A-Z0-9])")


def split_sentences(text: str) -> list[str]:
    out, start = [], 0
    for m in _SENT_END.finditer(text):
        out.append(text[start:m.end(1)].strip())
        start = m.end()
    tail = text[start:].strip()
    if tail:
        out.append(tail)
    return [s for s in out if s]


def chunk_text(text: str, max_chars: int) -> list[str]:
    """Split text at sentence boundaries into pieces no longer than max_chars."""
    if len(text) <= max_chars:
        return [text]
    chunks, cur = [], ""
    for sent in split_sentences(text):
        while len(sent) > max_chars:  # very long sentence: cut at a comma or space
            cut = max(sent.rfind(", ", 0, max_chars), sent.rfind(" ", 0, max_chars))
            cut = cut if cut > 0 else max_chars
            piece, sent = sent[:cut + 1].strip(), sent[cut + 1:].strip()
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(piece)
        if cur and len(cur) + 1 + len(sent) > max_chars:
            chunks.append(cur)
            cur = sent
        else:
            cur = f"{cur} {sent}".strip()
    if cur:
        chunks.append(cur)
    return chunks


def speakable(text: str) -> str:
    """Final pass before text goes to a TTS engine."""
    text = text.replace("*", "")
    text = re.sub(r"[\"“”«»]", "", text)    # segments are already split by speaker
    text = re.sub(r"\s*[—–]\s*", ", ", text)  # dashes read better as short pauses
    text = re.sub(r",\s*,", ",", text)
    text = re.sub(r"^[,\s]+|[,\s]+$", "", text)
    return _WS.sub(" ", text).strip()
