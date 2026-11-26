#!/usr/bin/env python3
"""M0-1: 检测 Codex / Claude Code / CodeBuddy 安装状态与版本。"""
import json
import shutil
import subprocess
import sys

AGENTS = {
    "codex": {
        "binary": "codex",
        "version_args": ["--version"],
        "app_server_args": ["app-server", "--help"],
    },
    "claude": {
        "binary": "claude",
        "version_args": ["--version"],
        "app_server_args": None,
    },
    "codebuddy": {
        "binary": "codebuddy-code",
        "version_args": ["--version"],
        "app_server_args": None,
    },
}


def run(args: list[str], timeout: int = 15) -> tuple[int, str]:
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except subprocess.TimeoutExpired:
        return -1, "timeout"
    except OSError as e:
        return -1, str(e)


def detect(name: str, spec: dict) -> dict:
    binary = spec["binary"]
    path = shutil.which(binary)
    result = {
        "agent": name,
        "binary": binary,
        "installed": path is not None,
        "path": path,
        "version": None,
        "capabilities": {},
    }
    if not path:
        return result

    code, out = run([binary, *spec["version_args"]])
    result["version"] = out.splitlines()[0] if out else f"exit={code}"

    if spec.get("app_server_args"):
        code, out = run([binary, *spec["app_server_args"]])
        result["capabilities"]["app_server"] = code == 0
        if out:
            result["capabilities"]["app_server_help_head"] = out.splitlines()[:5]
    return result


def main() -> int:
    results = [detect(name, spec) for name, spec in AGENTS.items()]
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())