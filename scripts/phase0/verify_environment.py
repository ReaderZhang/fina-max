#!/usr/bin/env python3
"""Phase 0 环境快照脚本（只读，不修改任何系统设置）。

用法：
    python scripts/phase0/verify_environment.py
    python scripts/phase0/verify_environment.py --json

只读取本机信息并打印 JSON，不发起网络请求，不写文件。
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def run(cmd: list[str], timeout: int = 15) -> dict:
    """执行只读命令，返回结构化结果；失败不抛异常。"""
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, check=False
        )
    except FileNotFoundError:
        return {"cmd": cmd, "found": False}
    except Exception as exc:  # pragma: no cover - 环境相关
        return {"cmd": cmd, "error": f"{type(exc).__name__}: {exc}"}
    return {
        "cmd": cmd,
        "found": True,
        "returncode": proc.returncode,
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr.strip(),
    }


def first_line(result: dict) -> str | None:
    if not result.get("found") or result.get("returncode") != 0:
        return None
    stdout = result.get("stdout", "")
    return stdout.splitlines()[0] if stdout else None


def sysctl(name: str) -> str | None:
    return first_line(run(["sysctl", "-n", name]))


def command_version(name: str, args: tuple[str, ...] = ("--version",)) -> dict:
    path = shutil.which(name)
    if not path:
        return {"installed": False}
    result = run([path, *args])
    return {
        "installed": True,
        "path": path,
        "version": first_line(result),
        "version_output": result.get("stdout") if result.get("found") else None,
    }


def pmset_settings() -> dict:
    raw = run(["pmset", "-g"])
    custom = run(["pmset", "-g", "custom"])
    battery = run(["pmset", "-g", "batt"])
    sleep_disabled = run(["pmset", "-g"])
    return {
        "pmset_g": raw.get("stdout"),
        "pmset_custom": custom.get("stdout"),
        "battery": battery.get("stdout"),
        "sleep_disabled_line": next(
            (
                line
                for line in (sleep_disabled.get("stdout") or "").splitlines()
                if "SleepDisabled" in line
            ),
            None,
        ),
    }


def disk_info() -> dict:
    usage = shutil.disk_usage(str(PROJECT_ROOT))
    return {
        "total_gib": round(usage.total / 1024**3, 1),
        "used_gib": round(usage.used / 1024**3, 1),
        "free_gib": round(usage.free / 1024**3, 1),
        "free_percent": round(usage.free / usage.total * 100, 1),
    }


def proxy_info() -> dict:
    keys = [
        "http_proxy",
        "https_proxy",
        "all_proxy",
        "no_proxy",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "NO_PROXY",
    ]
    env = {key: os.environ[key] for key in keys if key in os.environ}
    scutil = run(["scutil", "--proxy"])
    return {"environment": env, "system": scutil.get("stdout")}


def keychain_probe(service: str) -> dict:
    """只检查 Keychain 中是否存在条目，不读取也不打印密码内容。"""
    result = run(
        ["security", "find-generic-password", "-s", service],
        timeout=10,
    )
    if not result.get("found"):
        return {"service": service, "checked": False}
    return {
        "service": service,
        "checked": True,
        "exists": result.get("returncode") == 0,
        "returncode": result.get("returncode"),
    }


def env_file_info() -> dict:
    path = PROJECT_ROOT / ".env"
    if not path.exists():
        return {"path": str(path), "exists": False}
    mode = path.stat().st_mode & 0o777
    return {
        "path": str(path),
        "exists": True,
        "permissions": oct(mode),
        "permissions_ok": mode == 0o600,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 0 环境快照（只读）")
    parser.add_argument("--json", action="store_true", help="只输出 JSON")
    args = parser.parse_args()

    now = datetime.now(UTC).astimezone()
    uv = command_version("uv")
    uv_pythons = (
        run(["uv", "python", "list", "--only-installed"]).get("stdout") if uv["installed"] else None
    )

    info = {
        "collected_at": now.isoformat(timespec="seconds"),
        "timezone": str(now.tzinfo),
        "project_root": str(PROJECT_ROOT),
        "system": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "mac_ver": platform.mac_ver(),
            "sw_vers": run(["sw_vers"]).get("stdout"),
            "hw_model": sysctl("hw.model"),
            "cpu_brand": sysctl("machdep.cpu.brand_string"),
            "memory_gib": round(int(sysctl("hw.memsize") or 0) / 1024**3, 1),
            "kernel": platform.release(),
        },
        "disk": disk_info(),
        "python": {
            "executable_path_first": shutil.which("python3"),
            "version": sys.version,
            "prefix": sys.prefix,
            "base_prefix": getattr(sys, "base_prefix", sys.prefix),
            "which_all": run(["bash", "-lc", "which -a python3"]).get("stdout"),
            "conda_env": os.environ.get("CONDA_DEFAULT_ENV"),
            "conda_prefix": os.environ.get("CONDA_PREFIX"),
        },
        "tools": {
            "uv": uv,
            "uv_installed_pythons": uv_pythons,
            "node": command_version("node", ("-v",)),
            "npm": command_version("npm", ("-v",)),
            "pnpm": {"installed": bool(shutil.which("pnpm"))},
            "brew": command_version("brew"),
            "git": command_version("git"),
            "ruff": command_version("ruff"),
            "openclaw": {"installed": bool(shutil.which("openclaw"))},
            "ollama": {"installed": bool(shutil.which("ollama"))},
            "docker": {"installed": bool(shutil.which("docker"))},
        },
        "power": pmset_settings(),
        "proxy": proxy_info(),
        "secrets": {
            "env_deepseek_key_present": bool(os.environ.get("DEEPSEEK_API_KEY")),
            "keychain_deepseek": keychain_probe("DEEPSEEK_API_KEY"),
            "env_file": env_file_info(),
        },
        "git_repository": run(
            ["git", "-C", str(PROJECT_ROOT), "rev-parse", "--is-inside-work-tree"]
        ).get("stdout"),
    }

    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    s = info["system"]
    print("Phase 0 环境快照")
    print("=" * 60)
    print(f"采集时间：{info['collected_at']}（{info['timezone']}）")
    print(f"机型：{s['hw_model']} / {s['cpu_brand']} / {s['machine']}")
    print(f"系统：macOS {s['mac_ver'][0]}（{s['mac_ver'][2]}）")
    print(f"内存：{s['memory_gib']} GB；磁盘可用：{info['disk']['free_gib']} GiB")
    print(f"Python：{info['python']['version'].splitlines()[0]}（{info['python']['prefix']}）")
    print(f"uv：{uv.get('version')}（{uv.get('path')}）")
    print(f"Node：{(info['tools']['node'] or {}).get('version')}；npm：{(info['tools']['npm'] or {}).get('version')}")
    print(f"Homebrew：{(info['tools']['brew'] or {}).get('version')}；git：{(info['tools']['git'] or {}).get('version')}")
    print(f"代理环境变量：{info['proxy']['environment'] or '无'}")
    print(f"DeepSeek Key 环境变量：{'有' if info['secrets']['env_deepseek_key_present'] else '无'}")
    print(f"OpenClaw 已安装：{info['tools']['openclaw']['installed']}；Ollama 已安装：{info['tools']['ollama']['installed']}")
    print("=" * 60)
    print("使用 --json 输出完整 JSON。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
