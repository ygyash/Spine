"""Service tests with a fake voice engine: pytest -q tests/test_server.py"""
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
from make_sample_epub import make  # noqa: E402
from test_pipeline import SineEngine  # noqa: E402

from epub_audiobook.server import create_app  # noqa: E402

TOKEN = "test-token"
H = {"Authorization": f"Bearer {TOKEN}"}


def wait_ready(client, book_id, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        b = client.get(f"/api/books/{book_id}", headers=H).json()
        if b["status"] in ("ready", "failed"):
            return b
        time.sleep(0.3)
    raise AssertionError("book never finished")


def test_upload_narrate_stream(tmp_path):
    epub = tmp_path / "s.epub"
    make(str(epub))
    app = create_app(tmp_path / "lib", TOKEN, engine_obj=SineEngine())
    with TestClient(app) as client:
        assert client.get("/api/books").status_code == 401
        assert client.get("/api/health", headers=H).json()["ok"]
        r = client.post("/api/books", headers=H, files={"file": ("s.epub", epub.read_bytes(), "application/epub+zip")})
        assert r.status_code == 200, r.text
        book = r.json()
        assert book["title"] == "The Keeper's Light" and book["chapters_total"] == 3
        # same file again gives the same book
        again = client.post("/api/books", headers=H, files={"file": ("s.epub", epub.read_bytes(), "application/epub+zip")})
        assert again.json()["id"] == book["id"]
        done = wait_ready(client, book["id"])
        assert done["status"] == "ready", done
        assert all(c["status"] == "ready" and c["duration"] > 0 for c in done["chapters"])
        assert done["has_m4b"]
        audio = client.get(f"/api/books/{book['id']}/chapters/1/audio?token={TOKEN}")
        assert audio.status_code == 200 and audio.headers["content-type"] == "audio/mpeg"
        part = client.get(f"/api/books/{book['id']}/chapters/1/audio", headers=H | {"Range": "bytes=100-199"})
        assert part.status_code == 206 and len(part.content) == 100
        assert client.get(f"/api/books/{book['id']}/cover", headers=H).status_code == 200
        assert [b["id"] for b in client.get("/api/books", headers=H).json()] == [book["id"]]
        bad = client.post("/api/books", headers=H, files={"file": ("x.epub", b"not an epub", "application/epub+zip")})
        assert bad.status_code == 400
        assert client.delete(f"/api/books/{book['id']}", headers=H).status_code == 200
        assert client.get("/api/books", headers=H).json() == []
        assert client.get("/api/books/../../etc", headers=H).status_code == 404


def test_healthz_needs_no_token_and_m4b_can_be_skipped(tmp_path):
    epub = tmp_path / "s.epub"
    make(str(epub))
    app = create_app(tmp_path / "lib", TOKEN, engine_obj=SineEngine(), make_m4b=False)
    with TestClient(app) as client:
        assert client.get("/healthz").json() == {"ok": True}
        book = client.post("/api/books", headers=H,
                           files={"file": ("s.epub", epub.read_bytes(), "application/epub+zip")}).json()
        done = wait_ready(client, book["id"])
        assert done["status"] == "ready" and not done["has_m4b"]
        assert not (tmp_path / "lib" / "books" / book["id"] / "work").exists()


def test_worker_survives_an_engine_that_exits(tmp_path):
    """A missing voice model raises SystemExit; the book must show as failed, not hang."""
    class Broken(SineEngine):
        def synth(self, *a, **k):
            raise SystemExit("model files not found")

    epub = tmp_path / "s.epub"
    make(str(epub))
    app = create_app(tmp_path / "lib", TOKEN, engine_obj=Broken())
    with TestClient(app) as client:
        book = client.post("/api/books", headers=H,
                           files={"file": ("s.epub", epub.read_bytes(), "application/epub+zip")}).json()
        done = wait_ready(client, book["id"])
        assert done["status"] == "failed" and "model files" in done["error"]


def test_restart_clears_narrating_left_by_a_stopped_run(tmp_path):
    """A server stopped mid-chapter must not report that chapter as narrating after it starts again."""
    epub = tmp_path / "s.epub"
    make(str(epub))
    app = create_app(tmp_path / "lib", TOKEN, engine_obj=SineEngine(), start_worker=False)
    with TestClient(app) as client:
        book = client.post("/api/books", headers=H,
                           files={"file": ("s.epub", epub.read_bytes(), "application/epub+zip")}).json()
    lib = app.state.lib
    lib.update(book["id"], status="narrating")
    lib.update_chapter(book["id"], 1, status="ready", duration=1.0)
    lib.update_chapter(book["id"], 2, status="narrating")

    # Started again; keep the narrator from picking the book up, so we see what startup left.
    restarted = create_app(tmp_path / "lib", TOKEN, engine_obj=SineEngine())
    submitted = []
    restarted.state.worker.start = lambda: None
    restarted.state.worker.submit = submitted.append
    with TestClient(restarted) as client:
        b = client.get(f"/api/books/{book['id']}", headers=H).json()
    assert submitted == [book["id"]]
    assert b["status"] == "queued"
    assert [c["status"] for c in b["chapters"]] == ["ready", "queued", "queued"]
