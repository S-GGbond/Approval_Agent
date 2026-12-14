import json
import os
import tomllib
from pathlib import Path

import pytest

from backend.app.permissions import profiles


@pytest.fixture()
def fake_home(tmp_path, monkeypatch):
    monkeypatch.setenv("MACC_AGENTS_HOME", str(tmp_path))
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".codebuddy").mkdir()
    (tmp_path / ".config" / "opencode").mkdir(parents=True)
    (tmp_path / ".codex" / "config.toml").write_text(
        'model = "x"\napproval_policy = "on-request"\nsandbox_mode = "workspace-write"\n\n'
        '[model_providers.custom]\nname = "keep-me"\n',
        encoding="utf-8",
    )
    (tmp_path / ".claude" / "settings.json").write_text(
        json.dumps({"model": "m", "hooks": {"PreToolUse": []}}), encoding="utf-8"
    )
    (tmp_path / ".codebuddy" / "settings.json").write_text(
        json.dumps({"model": "m", "hooks": {"PreToolUse": []}}), encoding="utf-8"
    )
    (tmp_path / ".config" / "opencode" / "opencode.json").write_text(
        json.dumps({"model": "m", "mcp": {"a": {"enabled": True}}}), encoding="utf-8"
    )
    return tmp_path


def test_codex_manual_detected(fake_home):
    assert profiles.current_profile("codex") == "manual"


def test_codex_yolo_write_preserves_other_keys(fake_home):
    profiles.apply_profile("codex", "yolo")
    text = (fake_home / ".codex" / "config.toml").read_text(encoding="utf-8")
    assert 'approval_policy = "never"' in text
    assert 'sandbox_mode = "danger-full-access"' in text
    assert '[model_providers.custom]' in text and 'name = "keep-me"' in text
    assert profiles.current_profile("codex") == "yolo"
    assert (fake_home / ".codex" / "config.toml.macc.bak").exists()


def test_codex_roundtrip_back_to_manual(fake_home):
    profiles.apply_profile("codex", "yolo")
    profiles.apply_profile("codex", "manual")
    assert profiles.current_profile("codex") == "manual"


def test_claude_yolo_write_preserves_hooks(fake_home):
    profiles.apply_profile("claude", "yolo")
    data = json.loads((fake_home / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert data["permissions"]["defaultMode"] == "bypassPermissions"
    assert data["model"] == "m"
    assert data["hooks"] == {"PreToolUse": []}
    assert profiles.current_profile("claude") == "yolo"


@pytest.mark.parametrize("profile", ["manual", "acceptEdits", "plan", "dontAsk", "yolo"])
def test_codebuddy_all_profiles(fake_home, profile):
    profiles.apply_profile("codebuddy", profile)
    assert profiles.current_profile("codebuddy") == profile


def test_opencode_allow_and_ask(fake_home):
    profiles.apply_profile("opencode", "allow")
    data = json.loads((fake_home / ".config" / "opencode" / "opencode.json").read_text(encoding="utf-8"))
    assert data["permission"] == {"edit": "allow", "bash": "allow", "webfetch": "allow"}
    assert data["mcp"] == {"a": {"enabled": True}}
    assert profiles.current_profile("opencode") == "allow"
    profiles.apply_profile("opencode", "ask")
    assert profiles.current_profile("opencode") == "ask"


def test_unsupported_agent_rejected(fake_home):
    with pytest.raises(ValueError):
        profiles.apply_profile("ghost", "yolo")


def test_describe_contains_all_agents(fake_home):
    payload = profiles.describe()
    ids = {item["id"] for item in payload["agents"]}
    assert ids == {"codex", "claude", "codebuddy", "opencode", "grok"}
    assert all(item["supported"] for item in payload["agents"])

def test_codex_detects_profile_section(fake_home):
    (fake_home / ".codex" / "config.toml").write_text(
        'model = "x"\n\n[profiles.yolo]\napproval_policy = "never"\n'
        'sandbox_mode = "danger-full-access"\n\n[tui]\nx = 1\n',
        encoding="utf-8",
    )
    assert profiles.current_profile("codex") == "yolo"


def test_codex_write_inserts_top_level_before_first_section(fake_home):
    (fake_home / ".codex" / "config.toml").write_text(
        'model = "x"\n\n[profiles.yolo]\napproval_policy = "never"\n'
        'sandbox_mode = "danger-full-access"\n',
        encoding="utf-8",
    )
    profiles.apply_profile("codex", "manual")
    text = (fake_home / ".codex" / "config.toml").read_text(encoding="utf-8")
    assert text.index('approval_policy = "on-request"') < text.index("[profiles.yolo]")
    assert "[profiles.yolo]" in text and 'sandbox_mode = "danger-full-access"' in text
    assert profiles.current_profile("codex") == "manual"


def test_describe_reports_config_path(fake_home):
    payload = profiles.describe()
    codex = next(item for item in payload["agents"] if item["id"] == "codex")
    claude = next(item for item in payload["agents"] if item["id"] == "claude")
    assert codex["config_path"] == str(fake_home / ".codex" / "config.toml")
    assert claude["config_path"] == str(fake_home / ".claude" / "settings.json")


def test_describe_reads_live_file(fake_home):
    # 直接改配置文件，describe 必须反映文件内容（不是缓存的写入值）
    path = fake_home / ".claude" / "settings.json"
    path.write_text(json.dumps({"permissions": {"defaultMode": "bypassPermissions"}}), encoding="utf-8")
    claude = next(item for item in profiles.describe()["agents"] if item["id"] == "claude")
    assert claude["current"] == "yolo"


@pytest.mark.parametrize("mode", ["default", "auto", "acceptEdits", "plan", "dontAsk", "bypassPermissions"])
def test_codebuddy_native_mode_preserves_hooks(fake_home, mode):
    profiles.apply_native_control("codebuddy", "defaultMode", mode)
    path = fake_home / ".codebuddy" / "settings.json"
    assert json.loads(path.read_text()) == {
        "model": "m", "hooks": {"PreToolUse": []}, "permissions": {"defaultMode": mode},
    }
    codebuddy = next(agent for agent in profiles.describe()["agents"] if agent["id"] == "codebuddy")
    assert codebuddy["controls"][0]["current"] == mode


def test_grok_native_mode_preserves_claude_hook_isolation(fake_home):
    path = fake_home / ".grok" / "config.toml"
    path.parent.mkdir()
    path.write_text('[ui]\npermission_mode = "bypassPermissions" # mode\n\n[compat.claude]\nhooks = false\n')
    grok = next(agent for agent in profiles.describe()["agents"] if agent["id"] == "grok")
    assert grok["controls"][0]["current"] == "always-approve"
    profiles.apply_native_control("grok", "permission_mode", "auto")
    updated = path.read_text()
    assert 'permission_mode = "auto" # mode' in updated
    assert tomllib.loads(updated)["compat"]["claude"]["hooks"] is False


def test_opencode_native_mode_preserves_jsonc_permissions(fake_home, monkeypatch):
    path = fake_home / ".config" / "opencode" / "opencode.jsonc"
    path.write_text('{\n  // User permissions\n  "permission": {"bash": {"*": "deny",},},\n}\n')
    monkeypatch.setattr(profiles, "agent_config_path", lambda agent: path if agent == "opencode" else None)
    profiles.apply_native_control("opencode", "default_agent", "plan")
    profiles.apply_native_control("opencode", "default_agent", "build")
    assert '// User permissions\n  "permission": {"bash": {"*": "deny",},},' in path.read_text()
    assert profiles._native_values("opencode", path) == {"default_agent": "build", "permission": "自定义规则"}


def test_opencode_native_approval_keeps_other_tool_rules(fake_home):
    path = fake_home / ".config" / "opencode" / "opencode.json"
    path.write_text(json.dumps({
        "default_agent": "plan",
        "permission": {"bash": {"*": "deny", "git status": "ask"}, "read": "deny"},
    }))
    profiles.apply_native_control("opencode", "permission", "allow")
    config = json.loads(path.read_text())
    assert config["default_agent"] == "plan"
    assert config["permission"] == {
        "bash": {"*": "allow", "git status": "ask"}, "read": "deny", "edit": "allow", "webfetch": "allow",
    }
    assert list(config["permission"]["bash"]) == ["*", "git status"]
