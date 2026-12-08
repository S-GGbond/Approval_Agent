from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import clipboard
from backend.app.main import create_app


@pytest.fixture()
def client():
    app, bridge = create_app()
    bridge.token = "t"
    return TestClient(app)


HEADERS = {"x-hook-token": "t"}


def test_uri_list_extracts_existing_paths(monkeypatch, tmp_path):
    first = tmp_path / "a b.txt"
    second = tmp_path / "c.txt"
    first.write_text("x", encoding="utf-8")
    second.write_text("y", encoding="utf-8")
    raw = f"file://{str(first).replace(' ', '%20')}\nfile://{second}\n"
    monkeypatch.setattr(clipboard.platforms, "clipboard_paths_text", lambda: raw)
    monkeypatch.setattr(clipboard.platforms, "clipboard_text", lambda: "")
    monkeypatch.setattr(clipboard.platforms, "clipboard_image_bytes", lambda: b"")
    result = clipboard.read_clipboard()
    assert result["kind"] == "files"
    assert result["paths"] == [str(first), str(second)]


def test_gnome_copied_files_format(monkeypatch, tmp_path):
    target_file = tmp_path / "shot.png"
    target_file.write_text("x", encoding="utf-8")
    monkeypatch.setattr(clipboard.platforms, "clipboard_paths_text", lambda: f"copy\nfile://{target_file}\n")
    monkeypatch.setattr(clipboard.platforms, "clipboard_text", lambda: "")
    monkeypatch.setattr(clipboard.platforms, "clipboard_image_bytes", lambda: b"")
    result = clipboard.read_clipboard()
    assert result["paths"] == [str(target_file)]


def test_image_fallback_saves_temp_file(monkeypatch):
    monkeypatch.setattr(clipboard.platforms, "clipboard_paths_text", lambda: "")
    monkeypatch.setattr(clipboard.platforms, "clipboard_text", lambda: "")
    monkeypatch.setattr(clipboard.platforms, "clipboard_image_bytes", lambda: b"\x89PNG\r\n\x1a\nfake")
    result = clipboard.read_clipboard()
    assert result["kind"] == "image"
    assert result["paths"] and Path(result["paths"][0]).exists()


def test_none_when_clipboard_has_no_file(monkeypatch):
    monkeypatch.setattr(clipboard.platforms, "clipboard_paths_text", lambda: "")
    monkeypatch.setattr(clipboard.platforms, "clipboard_text", lambda: "just some text")
    monkeypatch.setattr(clipboard.platforms, "clipboard_image_bytes", lambda: b"")
    result = clipboard.read_clipboard()
    assert result["kind"] == "text"
    assert result["text"] == "just some text"


def test_clipboard_api(client, monkeypatch):
    monkeypatch.setattr("backend.app.main.read_clipboard",
                        lambda: {"paths": ["/tmp/x.png"], "kind": "files"})
    assert client.post("/api/clipboard/paste", json={}).status_code == 401
    response = client.post("/api/clipboard/paste", headers=HEADERS, json={})
    assert response.status_code == 200
    assert response.json()["paths"] == ["/tmp/x.png"]