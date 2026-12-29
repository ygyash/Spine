"""Command line: epub-audiobook inspect | direct | narrate | make | fetch-models | voices"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__


def parse_range(spec: str | None) -> set[int] | None:
    if not spec:
        return None
    out: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            out.update(range(int(a), int(b) + 1))
        elif part:
            out.add(int(part))
    return out


def cmd_inspect(a) -> None:
    from .epub_reader import read_epub
    book = read_epub(a.epub, min_words=a.min_words)
    print(f"{book.title} by {book.author} ({book.language}), cover: {'yes' if book.cover else 'no'}")
    total = 0
    for c in book.chapters:
        total += c.word_count
        print(f"  {c.index:3d}. {c.title[:60]:<60} {c.word_count:>7,} words")
    minutes = total / 155
    length = f"{minutes / 60:.1f} hours" if minutes >= 60 else f"{max(1, round(minutes))} minutes"
    print(f"  {len(book.chapters)} chapters, {total:,} words, about {length} of audio at normal speed")


def cmd_direct(a) -> None:
    from .direction import build_cast, flat_direct, guess_genders, heuristic_direct, write_scripts
    from .epub_reader import read_epub
    book = read_epub(a.epub, min_words=a.min_words)
    wanted = parse_range(a.chapters)
    chapters = [c for c in book.chapters if not wanted or c.index in wanted]
    if not chapters:
        raise SystemExit("No chapters matched. Run 'inspect' to see the chapter numbers.")
    out = Path(a.out)
    genders = guess_genders(book.chapters)
    hints = {name: {"gender": g} for name, g in genders.items()}
    if a.director == "claude":
        from .claude_director import ClaudeDirector, explain_auth_error
        director = ClaudeDirector(book.title, book.author, model=a.model, effort=a.effort)
        scripts = []
        for c in chapters:
            print(f"directing {c.index}. {c.title} ({c.word_count:,} words) with Claude")
            try:
                scripts.append(director.direct(c))
            except Exception as e:  # noqa: BLE001
                if type(e).__name__ in ("AuthenticationError", "PermissionDeniedError"):
                    raise SystemExit(explain_auth_error(e))
                raise
        hints = hints | director.cast_hints()
        print(f"Claude usage: {director.usage['input_tokens']:,} input and "
              f"{director.usage['output_tokens']:,} output tokens")
    elif a.director == "none":
        scripts = [flat_direct(c) for c in chapters]
    else:
        scripts = [heuristic_direct(c, genders) for c in chapters]
    cast = build_cast(scripts, hints)
    write_scripts(out, book, scripts, cast)
    n = sum(len(s.segments) for s in scripts)
    print(f"wrote {len(scripts)} chapter scripts ({n:,} segments) to {out / 'script'}")
    print(f"cast: {len(cast['speakers'])} speakers in {out / 'cast.json'} (edit voices there if you like)")


def _engine(a):
    from .engines import get_engine
    return get_engine(a.engine, model_dir=a.model_dir, quality=a.quality, openai_model=a.openai_model)


def cmd_narrate(a) -> None:
    from .render import NarrationOptions, narrate_book
    opts = NarrationOptions(speed=a.speed, expressiveness=a.expressiveness, multi_voice=not a.single_voice,
                            pitch_shift=not a.no_pitch, bitrate=a.bitrate, loudness=a.loudness, force=a.force)
    formats = {f.strip() for f in a.format.split(",") if f.strip()}
    files = narrate_book(Path(a.out), _engine(a), a.voice, opts, parse_range(a.chapters), formats, a.preview)
    for f in files:
        print(f"  {f}")


def cmd_make(a) -> None:
    cmd_direct(a)
    cmd_narrate(a)


def cmd_fetch(a) -> None:
    from .engines import fetch_models
    fetch_models(a.model_dir, a.quality)


def cmd_voices(a) -> None:
    eng = _engine(a)
    if a.engine == "kokoro":
        voices = sorted(eng.k.get_voices())
        print("Kokoro voices (first letter = language: a US, b UK, h Hindi, e Spanish, f French, i Italian, "
              "j Japanese, p Portuguese, z Mandarin; second letter f/m = female/male):")
        print("  " + ", ".join(voices))
    else:
        print("female:", ", ".join(eng.female_voices))
        print("male:  ", ", ".join(eng.male_voices))
        if a.engine == "edge":
            print("Full list: edge-tts --list-voices")


def cmd_serve(a) -> None:
    from .server import serve
    serve(a.data, a.host, a.port, a.engine, a.voice, a.director, a.model_dir, a.quality, make_m4b=not a.no_m4b)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="epub-audiobook",
                                description="Turn an EPUB into an expressive audiobook: direct, then narrate.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def book_args(sp):
        sp.add_argument("epub", help="path to the .epub file")
        sp.add_argument("--min-words", type=int, default=40, help="skip sections shorter than this (default 40)")

    def direct_args(sp):
        sp.add_argument("-o", "--out", required=True, help="project folder for scripts and audio")
        sp.add_argument("--chapters", help="which chapters, e.g. 1-3,7 (default all)")
        sp.add_argument("--director", choices=["heuristic", "claude", "none"], default="heuristic",
                        help="how to add intonation: heuristic (offline), claude (reads the story), none (flat)")
        sp.add_argument("--model", default="claude-opus-5-6", help="Claude model for --director claude")
        sp.add_argument("--effort", default="low", choices=["low", "medium", "high", "xhigh", "max"],
                        help="Claude effort for --director claude (default low)")

    def narrate_args(sp, with_out=True):
        if with_out:
            sp.add_argument("out", help="project folder made by 'direct'")
            sp.add_argument("--chapters", help="which chapters to narrate, e.g. 1-3,7 (default all)")
        engine_args(sp)
        sp.add_argument("--voice", help="narrator voice (default: kokoro af_heart, edge en-US-AndrewNeural, openai fable)")
        sp.add_argument("--speed", type=float, default=1.0, help="overall speed, e.g. 0.9 or 1.15")
        sp.add_argument("--expressiveness", type=float, default=1.0,
                        help="how strongly directions change the voice: 0 flat, 1 default, 2 theatrical")
        sp.add_argument("--single-voice", action="store_true", help="narrator voices every character")
        sp.add_argument("--no-pitch", action="store_true", help="don't pitch-shift for emotion (kokoro)")
        sp.add_argument("--format", default="mp3,m4b", help="outputs: mp3, m4b or both (default mp3,m4b)")
        sp.add_argument("--bitrate", default="64k", help="audio bitrate (default 64k, fine for speech)")
        sp.add_argument("--loudness", type=float, default=-18.0, help="target loudness in LUFS (default -18)")
        sp.add_argument("--preview", type=int, metavar="N", help="only the first N segments of the first chapter, to preview.mp3")
        sp.add_argument("--force", action="store_true", help="re-narrate chapters even if unchanged")

    def engine_args(sp):
        sp.add_argument("--engine", choices=["kokoro", "edge", "openai"], default="kokoro")
        sp.add_argument("--model-dir", help="folder with Kokoro model files (default ~/.cache/epub-audiobook)")
        sp.add_argument("--quality", choices=["full", "int8"], default="full",
                        help="Kokoro model: full (310 MB) or int8 (88 MB, faster, nearly as good)")
        sp.add_argument("--openai-model", default="gpt-4o-mini-tts")

    sp = sub.add_parser("inspect", help="list the chapters the tool finds")
    book_args(sp)
    sp.set_defaults(func=cmd_inspect)

    sp = sub.add_parser("direct", help="step 1: write narration scripts with intonation directions")
    book_args(sp)
    direct_args(sp)
    sp.set_defaults(func=cmd_direct)

    sp = sub.add_parser("narrate", help="step 2: narrate the scripts into MP3 chapters and an M4B")
    narrate_args(sp)
    sp.set_defaults(func=cmd_narrate)

    sp = sub.add_parser("make", help="both steps in one go")
    book_args(sp)
    direct_args(sp)
    narrate_args(sp, with_out=False)
    sp.set_defaults(func=cmd_make)

    sp = sub.add_parser("fetch-models", help="download the free Kokoro voice model")
    sp.add_argument("--model-dir")
    sp.add_argument("--quality", choices=["full", "int8"], default="full")
    sp.set_defaults(func=cmd_fetch)

    sp = sub.add_parser("serve", help="run the service the Android app talks to (needs AUDIOBOOK_TOKEN)")
    sp.add_argument("--data", default="library", help="folder for uploaded books and audio (default ./library)")
    sp.add_argument("--host", default="0.0.0.0")
    sp.add_argument("--port", type=int, default=8750)
    sp.add_argument("--voice", help="narrator voice")
    sp.add_argument("--director", choices=["heuristic", "claude"], default="heuristic")
    sp.add_argument("--no-m4b", action="store_true",
                    help="skip the whole-book M4B (the app only needs chapter MP3s; halves storage)")
    engine_args(sp)
    sp.set_defaults(func=cmd_serve)

    sp = sub.add_parser("voices", help="list voices for an engine")
    engine_args(sp)
    sp.set_defaults(func=cmd_voices)
    return p


def main(argv=None) -> None:
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except KeyboardInterrupt:
        print("\nstopped. Run the same command again to pick up where it left off.", file=sys.stderr)
        sys.exit(130)


if __name__ == "__main__":
    main()
