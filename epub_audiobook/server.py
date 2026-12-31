"""A small self-hosted service: upload an EPUB, get chapters narrated one by one.

Run:  AUDIOBOOK_TOKEN=some-long-secret epub-audiobook serve --data ./library
The Android app talks to this service. Every request needs the token, sent as
"Authorization: Bearer <token>" (or ?token=<token> for audio and cover links).

Endpoints (all under /api):
  GET    /health                          -> {"ok": true}
  POST   /books            (file=@x.epub) -> book summary (same book twice = same id)
  GET    /books                           -> [book summary]
  GET    /books/{id}                      -> book with chapters and their status
  GET    /books/{id}/cover                -> cover image
  GET    /books/{id}/chapters/{n}/audio   -> chapter MP3 (supports seeking)
  GET    /books/{id}/m4b                  -> whole book once every chapter is ready
  DELETE /books/{id}
"""
from __future__ import annotations

import hashlib
import json
import os
import queue
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

MAX_UPLOAD = 300 * 1024 * 1024
STATE_LOCK = threading.RLock()


# --------------------------------------------------------------------------
# Library on disk
# --------------------------------------------------------------------------

class Library:
    def __init__(self, root: Path):
        self.root = Path(root)
        (self.root / "books").mkdir(parents=True, exist_ok=True)

    def book_dir(self, book_id: str) -> Path:
        if not book_id.isalnum() or len(book_id) > 32:
            raise HTTPException(404, "No such book")
        return self.root / "books" / book_id

    def state(self, book_id: str) -> dict:
        p = self.book_dir(book_id) / "state.json"
        if not p.exists():
            raise HTTPException(404, "No such book")
        with STATE_LOCK:
            return json.loads(p.read_text(encoding="utf-8"))

    def save(self, st: dict) -> None:
        d = self.book_dir(st["id"])
        with STATE_LOCK:
            tmp = d / "state.json.tmp"
            tmp.write_text(json.dumps(st, indent=1, ensure_ascii=False), encoding="utf-8")
            tmp.replace(d / "state.json")

    def update(self, book_id: str, **changes) -> dict:
        with STATE_LOCK:
            st = self.state(book_id)
            st.update(changes)
            self.save(st)
            return st

    def update_chapter(self, book_id: str, index: int, **changes) -> None:
        with STATE_LOCK:
            st = self.state(book_id)
            for c in st["chapters"]:
                if c["index"] == index:
                    c.update(changes)
            self.save(st)

    def all_ids(self) -> list[str]:
        return [p.parent.name for p in (self.root / "books").glob("*/state.json")]

    def reset_interrupted(self, book_id: str) -> None:
        """After a restart nothing is narrating yet: put back to queued what a stopped run left as in progress."""
        with STATE_LOCK:
            st = self.state(book_id)
            if st["status"] in ("directing", "narrating"):
                st["status"] = "queued"
            for c in st["chapters"]:
                if c["status"] == "narrating":
                    c["status"] = "queued"
            self.save(st)


def summary(st: dict) -> dict:
    ready = sum(1 for c in st["chapters"] if c["status"] == "ready")
    return {k: st.get(k) for k in ("id", "title", "author", "status", "error", "created", "has_cover")} | {
        "chapters_total": len(st["chapters"]),
        "chapters_ready": ready,
        "duration_ready": round(sum(c.get("duration") or 0 for c in st["chapters"] if c["status"] == "ready"), 1),
    }


# --------------------------------------------------------------------------
# Background narration
# --------------------------------------------------------------------------

def keep_awake():
    """On a Mac, stop idle sleep while a book is being narrated (the lid still sleeps it)."""
    if sys.platform != "darwin" or not shutil.which("caffeinate"):
        return None
    try:
        return subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
    except OSError:
        return None


class Narrator(threading.Thread):
    """One worker narrates one book at a time, chapter 1 first, so listening can start early."""

    def __init__(self, lib: Library, engine_name: str, voice: str | None, director: str,
                 model_dir: str | None, quality: str, engine=None, make_m4b: bool = True):
        super().__init__(daemon=True, name="narrator")
        self.lib, self.engine_name, self.voice, self.director = lib, engine_name, voice, director
        self.model_dir, self.quality = model_dir, quality
        self.engine = engine
        self._engine_given = engine is not None
        self.make_m4b = make_m4b
        self.jobs: "queue.Queue[str]" = queue.Queue()
        self.current: str | None = None

    def submit(self, book_id: str) -> None:
        self.jobs.put(book_id)

    def run(self) -> None:
        while True:
            book_id = self.jobs.get()
            self.current = book_id
            awake = keep_awake()
            try:
                self.process(book_id)
            except BaseException as e:  # noqa: BLE001  (SystemExit from a missing model must not kill the worker)
                if isinstance(e, KeyboardInterrupt):
                    raise
                traceback.print_exc()
                try:
                    self.lib.update(book_id, status="failed", error=(str(e) or type(e).__name__)[:300])
                except Exception:  # noqa: BLE001
                    pass
            finally:
                if awake is not None:
                    awake.terminate()
                self.current = None
                if self.jobs.empty() and not self._engine_given:
                    self.engine = None  # free the voice model's memory while idle (saves cost on hosted servers)
                d = self.lib.root / "books" / book_id
                try:
                    if json.loads((d / "state.json").read_text())["status"] == "deleted":
                        shutil.rmtree(d, ignore_errors=True)
                except Exception:  # noqa: BLE001
                    pass

    def _engine(self):
        if self.engine is None:
            from .engines import get_engine
            self.engine = get_engine(self.engine_name, model_dir=self.model_dir, quality=self.quality)
        return self.engine

    def process(self, book_id: str) -> None:
        from .direction import build_cast, guess_genders, heuristic_direct, load_scripts, write_scripts
        from .epub_reader import read_epub
        from .render import NarrationOptions, encode_mp3, loudnorm_to_flac, render_chapter, resolve_cast, build_m4b

        d = self.lib.book_dir(book_id)
        st = self.lib.state(book_id)
        if st["status"] == "deleted":
            return
        if not (d / "script").exists():
            self.lib.update(book_id, status="directing", error=None)
            book = read_epub(str(d / "book.epub"))
            genders = guess_genders(book.chapters)
            hints = {n: {"gender": g} for n, g in genders.items()}
            if self.director == "claude":
                from .claude_director import ClaudeDirector
                director = ClaudeDirector(book.title, book.author)
                scripts = [director.direct(c) for c in book.chapters]
                hints |= director.cast_hints()
            else:
                scripts = [heuristic_direct(c, genders) for c in book.chapters]
            write_scripts(d, book, scripts, build_cast(scripts, hints))

        engine = self._engine()
        cast = resolve_cast(json.loads((d / "cast.json").read_text(encoding="utf-8")), engine, self.voice, True)
        meta = json.loads((d / "book.json").read_text(encoding="utf-8"))
        cover = d / meta["cover"] if meta.get("cover") else None
        opts = NarrationOptions()
        scripts = load_scripts(d)
        self.lib.update(book_id, status="narrating")
        total = len(scripts)
        for n, sc in enumerate(scripts, 1):
            mp3 = d / "mp3" / f"{sc.index:03d}.mp3"
            flac = d / "work" / f"{sc.index:03d}.flac"
            if mp3.exists() and flac.exists():
                continue
            if self.lib.state(book_id)["status"] == "deleted":
                return
            self.lib.update_chapter(book_id, sc.index, status="narrating")
            audio, sr = render_chapter(sc, engine, cast, opts)
            loudnorm_to_flac(audio, sr, flac, opts.loudness)
            encode_mp3(flac, mp3, meta, n, total, sc.title, cover, opts.bitrate)
            import soundfile as sf
            self.lib.update_chapter(book_id, sc.index, status="ready", duration=round(sf.info(str(flac)).duration, 2))
        if self.make_m4b:
            build_m4b([(sc.title, d / "work" / f"{sc.index:03d}.flac") for sc in scripts], d / "book.m4b", meta,
                      cover, opts.bitrate)
        shutil.rmtree(d / "work", ignore_errors=True)
        self.lib.update(book_id, status="ready", finished=time.time())


# --------------------------------------------------------------------------
# HTTP API
# --------------------------------------------------------------------------

def create_app(data_dir: str | Path, token: str | None, engine: str = "kokoro", voice: str | None = None,
               director: str = "heuristic", model_dir: str | None = None, quality: str = "full",
               engine_obj=None, start_worker: bool = True, make_m4b: bool = True) -> FastAPI:
    lib = Library(Path(data_dir))
    worker = Narrator(lib, engine, voice, director, model_dir, quality, engine=engine_obj, make_m4b=make_m4b)
    @asynccontextmanager
    async def lifespan(_app):
        if start_worker:
            worker.start()
            for book_id in sorted(lib.all_ids(), key=lambda i: lib.state(i).get("created", 0)):
                if lib.state(book_id)["status"] not in ("ready", "deleted"):
                    lib.reset_interrupted(book_id)
                    worker.submit(book_id)
        yield

    app = FastAPI(title="epub-audiobook", version="0.2.0", lifespan=lifespan)
    app.state.lib, app.state.worker = lib, worker

    def auth(request: Request) -> None:
        if not token:
            return
        header = request.headers.get("authorization", "")
        given = header[7:] if header.lower().startswith("bearer ") else request.query_params.get("token", "")
        if not secrets.compare_digest(given.encode(), token.encode()):
            raise HTTPException(401, "Missing or wrong token")

    @app.get("/healthz")
    def healthz():
        """No token needed: lets a host like Railway check the server is up. Reveals nothing."""
        return {"ok": True}

    @app.get("/api/health")
    def health(_: None = Depends(auth)):
        return {"ok": True, "engine": engine, "director": director, "working_on": worker.current}

    @app.post("/api/books")
    async def upload(file: UploadFile = File(...), _: None = Depends(auth)):
        from .epub_reader import read_epub
        h = hashlib.sha256()
        size = 0
        with tempfile.NamedTemporaryFile(delete=False, suffix=".epub", dir=lib.root) as tmp:
            while chunk := await file.read(1 << 20):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    tmp.close()
                    os.unlink(tmp.name)
                    raise HTTPException(413, "File too large")
                h.update(chunk)
                tmp.write(chunk)
        book_id = h.hexdigest()[:16]
        d = lib.root / "books" / book_id
        if (d / "state.json").exists() and lib.state(book_id)["status"] != "deleted":
            os.unlink(tmp.name)
            return summary(lib.state(book_id))
        try:
            book = read_epub(tmp.name)
        except Exception as e:  # noqa: BLE001
            os.unlink(tmp.name)
            raise HTTPException(400, f"That file couldn't be read as an EPUB: {e}") from e
        if not book.chapters:
            os.unlink(tmp.name)
            raise HTTPException(400, "No readable chapters found in that EPUB")
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        shutil.move(tmp.name, d / "book.epub")
        if book.cover:
            (d / f"cover.{book.cover_ext}").write_bytes(book.cover)
        st = {"id": book_id, "title": book.title, "author": book.author, "status": "queued", "error": None,
              "created": time.time(), "has_cover": bool(book.cover), "cover_file": f"cover.{book.cover_ext}" if book.cover else None,
              "original_name": file.filename,
              "chapters": [{"index": c.index, "title": c.title, "words": c.word_count, "status": "queued",
                            "duration": None} for c in book.chapters]}
        lib.save(st)
        worker.submit(book_id)
        return summary(st)

    @app.get("/api/books")
    def list_books(_: None = Depends(auth)):
        books = [lib.state(i) for i in lib.all_ids()]
        books = [b for b in books if b["status"] != "deleted"]
        return [summary(b) for b in sorted(books, key=lambda b: -b.get("created", 0))]

    @app.get("/api/books/{book_id}")
    def get_book(book_id: str, _: None = Depends(auth)):
        st = lib.state(book_id)
        if st["status"] == "deleted":
            raise HTTPException(404, "No such book")
        return summary(st) | {"chapters": st["chapters"], "has_m4b": (lib.book_dir(book_id) / "book.m4b").exists()}

    @app.get("/api/books/{book_id}/cover")
    def cover(book_id: str, _: None = Depends(auth)):
        st = lib.state(book_id)
        if not st.get("cover_file"):
            raise HTTPException(404, "No cover")
        return FileResponse(lib.book_dir(book_id) / st["cover_file"], headers={"Cache-Control": "max-age=86400"})

    @app.get("/api/books/{book_id}/chapters/{index}/audio")
    def chapter_audio(book_id: str, index: int, _: None = Depends(auth)):
        p = lib.book_dir(book_id) / "mp3" / f"{index:03d}.mp3"
        if not p.exists():
            raise HTTPException(404, "That chapter isn't ready yet")
        return FileResponse(p, media_type="audio/mpeg")

    @app.get("/api/books/{book_id}/m4b")
    def m4b(book_id: str, _: None = Depends(auth)):
        st = lib.state(book_id)
        p = lib.book_dir(book_id) / "book.m4b"
        if not p.exists():
            raise HTTPException(404, "The full book isn't ready yet")
        return FileResponse(p, media_type="audio/mp4", filename=f"{st['title']}.m4b")

    @app.delete("/api/books/{book_id}")
    def delete(book_id: str, _: None = Depends(auth)):
        lib.update(book_id, status="deleted")
        if worker.current != book_id:
            shutil.rmtree(lib.book_dir(book_id), ignore_errors=True)
        return {"deleted": book_id}

    return app


def serve(data: str, host: str, port: int, engine: str, voice: str | None, director: str,
          model_dir: str | None, quality: str, make_m4b: bool = True) -> None:
    import uvicorn
    token = os.environ.get("AUDIOBOOK_TOKEN")
    if not token and os.environ.get("AUDIOBOOK_ALLOW_NO_TOKEN") != "1":
        raise SystemExit("Set AUDIOBOOK_TOKEN to a long random secret first (the app sends it with every request). "
                         "For a quick local test only, AUDIOBOOK_ALLOW_NO_TOKEN=1 turns the check off.")
    if len(token or "") < 16 and os.environ.get("AUDIOBOOK_ALLOW_NO_TOKEN") != "1":
        raise SystemExit("AUDIOBOOK_TOKEN is too short; use at least 16 random characters.")
    port = int(os.environ.get("PORT", port))  # hosts like Railway choose the port
    app = create_app(data, token, engine, voice, director, model_dir, quality, make_m4b=make_m4b)
    print(f"library: {Path(data).resolve()}  engine: {engine}  director: {director}  port: {port}")
    uvicorn.run(app, host=host, port=port)
