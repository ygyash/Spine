"""Read an EPUB into an ordered list of chapters made of text blocks.

A block is one paragraph-level unit (paragraph, heading, list item, scene
break). Italic spans are kept as *asterisks* so the direction step can see
emphasis. Chapters follow the spine order; when the table of contents points
at anchors inside one file, that file is split at those anchors.
"""
from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field
from urllib.parse import unquote

import warnings

import ebooklib
from bs4 import BeautifulSoup, NavigableString, Tag, XMLParsedAsHTMLWarning
from ebooklib import epub

from .textclean import clean_block, normalize_heading

BLOCK_TAGS = {
    "p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "pre",
    "div", "section", "article", "dd", "dt", "figcaption", "td", "th", "hr",
}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
warnings.filterwarnings("ignore", category=UserWarning, module="ebooklib")
warnings.filterwarnings("ignore", category=FutureWarning, module="ebooklib")
SKIP_TAGS = {"script", "style", "head", "title", "nav", "svg", "math", "img"}
SCENE_BREAK_RE = re.compile(r"^[\s*•·⁂~#\-–—_.]{1,15}$")


@dataclass
class Block:
    kind: str  # "paragraph" | "heading" | "break"
    text: str


@dataclass
class Chapter:
    index: int
    title: str
    blocks: list[Block] = field(default_factory=list)

    @property
    def word_count(self) -> int:
        return sum(len(b.text.split()) for b in self.blocks if b.kind != "break")


@dataclass
class Book:
    title: str
    author: str
    language: str
    chapters: list[Chapter]
    cover: bytes | None = None
    cover_ext: str = "jpg"


def _meta(book: epub.EpubBook, name: str, default: str = "") -> str:
    vals = book.get_metadata("DC", name)
    return vals[0][0].strip() if vals and vals[0][0] else default


def _flatten_toc(toc, out: list[tuple[str, str]]):
    for entry in toc:
        if isinstance(entry, tuple) and len(entry) == 2:
            section, children = entry
            if getattr(section, "href", None):
                out.append((section.href, section.title))
            _flatten_toc(children, out)
        elif isinstance(entry, epub.Link):
            out.append((entry.href, entry.title))
        elif isinstance(entry, list):
            _flatten_toc(entry, out)


def _find_cover(book: epub.EpubBook) -> tuple[bytes | None, str]:
    items = list(book.get_items_of_type(ebooklib.ITEM_COVER))
    if not items:
        cover_id = None
        for _val, attrs in book.get_metadata("OPF", "meta"):
            if attrs.get("name") == "cover":
                cover_id = attrs.get("content")
        if cover_id:
            item = book.get_item_with_id(cover_id)
            if item is not None:
                items = [item]
    if not items:
        for item in book.get_items_of_type(ebooklib.ITEM_IMAGE):
            if "cover" in (item.get_name() or "").lower():
                items = [item]
                break
    if not items:
        return None, "jpg"
    item = items[0]
    name = (item.get_name() or "").lower()
    ext = "png" if name.endswith(".png") else "jpg"
    return item.get_content(), ext


NOTE_TEXT_RE = re.compile(r"\s*[\[(]?\s*(\d{1,3}|[*†‡§]|[ivx]{1,5})\s*[\])]?\s*", re.I)


def _is_note_marker(tag: Tag) -> bool:
    name = tag.name.lower()
    text = tag.get_text() or ""
    if name == "sup":
        return bool(NOTE_TEXT_RE.fullmatch(text))
    if name == "a":
        if tag.get("epub:type") in ("noteref", "footnote"):
            return True
        return bool(NOTE_TEXT_RE.fullmatch(text)) and "#" in (tag.get("href") or "")
    return False


def _inline_text(node: Tag) -> str:
    """Text of a block with italics marked as *x* and footnote refs dropped."""
    parts: list[str] = []
    for child in node.children:
        if isinstance(child, NavigableString):
            parts.append(str(child))
        elif isinstance(child, Tag):
            name = child.name.lower()
            if name in SKIP_TAGS:
                continue
            if name == "br":
                parts.append(" ")
            elif _is_note_marker(child):
                continue  # footnote markers like ¹ or [12]
            elif name in ("em", "i", "cite"):
                inner = _inline_text(child).strip()
                if inner:
                    parts.append(f" *{inner}* " if not parts or parts[-1].endswith(" ") else f"*{inner}*")
            else:
                parts.append(_inline_text(child))
    return "".join(parts)


def _is_leaf_block(tag: Tag) -> bool:
    return not any(isinstance(d, Tag) and d.name and d.name.lower() in BLOCK_TAGS for d in tag.descendants)


def _iter_blocks(body: Tag, anchor_ids: set[str]):
    """Yield ("anchor", id) and Block items in document order."""
    for el in body.descendants:
        if not isinstance(el, Tag) or not el.name:
            continue
        name = el.name.lower()
        if el.get("id") in anchor_ids:
            yield ("anchor", el.get("id"))
        if any(p.name and p.name.lower() in SKIP_TAGS for p in el.parents if isinstance(p, Tag)) or name in SKIP_TAGS:
            continue
        if name == "hr":
            yield Block("break", "")
            continue
        if name not in BLOCK_TAGS or not _is_leaf_block(el):
            continue
        raw = _inline_text(el)
        if SCENE_BREAK_RE.match(raw or "") and raw.strip():
            yield Block("break", "")
            continue
        text = clean_block(raw)
        if not text:
            continue
        if name in HEADING_TAGS:
            yield Block("heading", normalize_heading(text))
        else:
            yield Block("paragraph", text)


def read_epub(path: str, min_words: int = 40,
              skip_titles: str = r"^(contents|table of contents|copyright.*|index|also by.*|about the publisher)$") -> Book:
    book = epub.read_epub(path, options={"ignore_ncx": False})
    title = _meta(book, "title", "Untitled")
    author = _meta(book, "creator", "Unknown")
    language = _meta(book, "language", "en")
    cover, cover_ext = _find_cover(book)

    toc: list[tuple[str, str]] = []
    _flatten_toc(book.toc, toc)
    # href (file) -> list of (fragment or None, title)
    toc_by_file: dict[str, list[tuple[str | None, str]]] = {}
    for href, t in toc:
        href = unquote(href)
        file, _, frag = href.partition("#")
        toc_by_file.setdefault(posixpath.normpath(file), []).append((frag or None, (t or "").strip()))

    skip_re = re.compile(skip_titles, re.I) if skip_titles else None
    chapters: list[Chapter] = []

    for idref, _linear in book.spine:
        item = book.get_item_with_id(idref)
        if item is None or item.get_type() != ebooklib.ITEM_DOCUMENT:
            continue
        if isinstance(item, epub.EpubNav):
            continue
        name = posixpath.normpath(unquote(item.get_name()))
        entries = toc_by_file.get(name) or next(
            (v for k, v in toc_by_file.items() if k.endswith(name) or name.endswith(k)), [])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
            soup = BeautifulSoup(item.get_content(), "lxml")
        body = soup.body or soup
        anchors = {frag: t for frag, t in entries if frag}
        file_title = next((t for frag, t in entries if frag is None), None)

        current = Chapter(index=0, title=file_title or "")
        sections = [current]
        for piece in _iter_blocks(body, set(anchors)):
            if isinstance(piece, tuple):
                if current.blocks or current.title:
                    current = Chapter(index=0, title=anchors[piece[1]])
                    sections.append(current)
                else:
                    current.title = anchors[piece[1]]
                continue
            current.blocks.append(piece)

        for sec in sections:
            if not sec.blocks:
                continue
            first_heading = next((b.text for b in sec.blocks[:3] if b.kind == "heading"), None)
            sec.title = normalize_heading(sec.title) if sec.title else (first_heading or "")
            if skip_re and sec.title and skip_re.match(sec.title.strip()):
                continue
            if sec.word_count < min_words:
                continue
            # Avoid reading the title twice when the first heading repeats it.
            if not sec.blocks[0].kind == "heading":
                sec.blocks.insert(0, Block("heading", sec.title or f"Chapter {len(chapters) + 1}"))
            if not sec.title:
                sec.title = f"Chapter {len(chapters) + 1}"
            sec.index = len(chapters) + 1
            chapters.append(sec)

    return Book(title=title, author=author, language=language, chapters=chapters,
                cover=cover, cover_ext=cover_ext)
