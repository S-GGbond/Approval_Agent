import asyncio

import pytest
from fastapi.testclient import TestClient

from backend.app import dialogs
from backend.app.main import create_app


@pytest.fixture()
def config_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("MACC_CONFIG_DIR", str(tmp_path / "macc"))
    return tmp_path / "macc"


@pytest.fixture()
def client():
    app, bridge = create_app()
    bridge.token = "t"
    return TestClient(app)


HEADERS = {"x-hook-token": "t"}


def test_workspaces_empty_then_remember(client, config_dir, tmp_path):
    assert client.get("/api/workspaces", headers=HEADERS).json() == {"workspaces": []}
    target = tmp_path / "project-a"
    target.mkdir()
    response = client.post("/api/workspaces", headers=HEADERS, json={"path": str(target)})
    assert response.status_code == 200
    paths = [item["path"] for item in response.json()["workspaces"]]
    assert str(target.resolve()) in paths


def test_remember_rejects_non_directory(client, config_dir):
    response = client.post("/api/workspaces", headers=HEADERS, json={"path": "/definitely/not/here"})
    assert response.status_code == 400


def test_workspaces_dedupe_and_order(client, config_dir, tmp_path):
    first = tmp_path / "one"
    second = tmp_path / "two"
    first.mkdir()
    second.mkdir()
    dialogs.remember_workspace(str(first))
    dialogs.remember_workspace(str(second))
    dialogs.remember_workspace(str(first))
    paths = [item["path"] for item in dialogs.list_workspaces()]
    assert paths[0] == str(first.resolve())
    assert paths.count(str(first.resolve())) == 1


def test_pick_directory_api_uses_backend(monkeypatch, client):
    monkeypatch.setattr("backend.app.main.pick_directory", lambda initial=None: "/tmp")
    response = client.post("/api/dialogs/pick-directory", headers=HEADERS, json={})
    assert response.status_code == 200
    assert response.json()["path"] == "/tmp"


def test_pick_directory_api_cancelled(monkeypatch, client):
    monkeypatch.setattr("backend.app.main.pick_directory", lambda initial=None: None)
    response = client.post("/api/dialogs/pick-directory", headers=HEADERS, json={})
    assert response.status_code == 200
    assert response.json()["path"] is None