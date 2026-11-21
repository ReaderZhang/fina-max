#!/usr/bin/env python3
"""Phase 0 保底推送渠道验证。

默认验证本机 macOS 通知：
  1. 调用 osascript 发送通知（普通环境和模拟 launchd 的 env -i 环境各一次）；
  2. 只读查询 macOS 通知中心数据库，确认系统确实登记了本条通知；
  3. 只读检查当前是否处于专注模式（专注模式会静默横幅）。

可选渠道（需要各自的凭据，通过环境变量提供）：
  BARK_KEY            例如 https://api.day.app/<key> 里的 key
  PUSHPLUS_TOKEN      PushPlus 的 token
  WECOM_WEBHOOK_URL   企业微信群机器人 webhook（仅企业微信群，不是个人微信）

用法：
    python scripts/phase0/verify_push.py
    BARK_KEY=xxx python scripts/phase0/verify_push.py
"""

from __future__ import annotations

import argparse
import json
import os
import plistlib
import sqlite3
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")
NOTIFICATION_DB = Path(
    os.path.expanduser("~/Library/Group Containers/group.com.apple.usernoted/db2/db")
)
DND_ASSERTIONS = Path(os.path.expanduser("~/Library/DoNotDisturb/DB/Assertions.json"))


def run_osascript(body: str, title: str, subtitle: str, minimal_env: bool = False) -> dict:
    script = (
        f'display notification "{body}" with title "{title}" '
        f'subtitle "{subtitle}"'
    )
    env = None
    if minimal_env:
        env = {"HOME": os.path.expanduser("~"), "PATH": "/usr/bin:/bin"}
    started = time.perf_counter()
    proc = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
    )
    return {
        "minimal_env": minimal_env,
        "returncode": proc.returncode,
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr.strip(),
        "elapsed_s": round(time.perf_counter() - started, 3),
    }


def find_notification(token: str) -> dict | None:
    """只读通知中心数据库，查找正文包含 token 的最近记录。"""
    if not NOTIFICATION_DB.exists():
        return None
    try:
        connection = sqlite3.connect(f"file:{NOTIFICATION_DB}?mode=ro", uri=True, timeout=5)
        rows = connection.execute(
            """
            SELECT r.rec_id, a.identifier, r.delivered_date, r.presented, r.data
            FROM record r JOIN app a ON a.app_id = r.app_id
            ORDER BY r.rec_id DESC LIMIT 50
            """
        ).fetchall()
        connection.close()
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}

    for rec_id, identifier, delivered, presented, data in rows:
        try:
            plist = plistlib.loads(data)
        except Exception:
            continue
        body = str(plist.get("req", {}).get("body") or "")
        if token in body:
            return {
                "rec_id": rec_id,
                "app": identifier,
                "body": body,
                "presented": presented,
                "delivered_date": float(delivered) if delivered is not None else None,
            }
    return None


def focus_state() -> dict:
    if not DND_ASSERTIONS.exists():
        return {"assertions_file": False}
    try:
        data = json.loads(DND_ASSERTIONS.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"assertions_file": True, "error": f"{type(exc).__name__}: {exc}"}
    modes = []
    for record in data.get("data", []):
        for assertion in record.get("storeAssertionRecords", []):
            details = assertion.get("assertionDetails", {})
            modes.append(
                {
                    "mode": details.get("assertionDetailsModeIdentifier"),
                    "started": assertion.get("assertionStartDateTimestamp"),
                    "lifetime": details.get("assertionDetailsLifetime", {}).get(
                        "assertionDetailsLifetimeType"
                    ),
                }
            )
    return {"assertions_file": True, "assertions": modes}


def http_json(url: str, payload: dict | None = None) -> tuple[int, dict | str]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "fina-max-phase0"},
        method="POST" if payload is not None else "GET",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        text = response.read().decode("utf-8", errors="replace")
    try:
        return response.status, json.loads(text)
    except json.JSONDecodeError:
        return response.status, text


def check_bark() -> dict:
    key = os.environ.get("BARK_KEY", "").strip()
    if not key:
        return {"status": "skip", "reason": "未设置 BARK_KEY"}
    title = urllib.parse.quote("投资助理 Phase 0")
    body = urllib.parse.quote(f"Bark 测试 {int(time.time())}")
    try:
        status, payload = http_json(f"https://api.day.app/{key}/{title}/{body}?group=fina-max")
        ok = status == 200 and isinstance(payload, dict) and payload.get("code") == 200
        return {"status": "pass" if ok else "fail", "http": status, "response": payload}
    except Exception as exc:
        return {"status": "fail", "error": f"{type(exc).__name__}: {exc}"}


def check_pushplus() -> dict:
    token = os.environ.get("PUSHPLUS_TOKEN", "").strip()
    if not token:
        return {"status": "skip", "reason": "未设置 PUSHPLUS_TOKEN"}
    try:
        status, payload = http_json(
            "https://www.pushplus.plus/send",
            {
                "token": token,
                "title": "投资助理 Phase 0",
                "content": f"PushPlus 测试 {int(time.time())}",
                "template": "txt",
            },
        )
        ok = status == 200 and isinstance(payload, dict) and payload.get("code") == 200
        return {"status": "pass" if ok else "fail", "http": status, "response": payload}
    except Exception as exc:
        return {"status": "fail", "error": f"{type(exc).__name__}: {exc}"}


def check_wecom() -> dict:
    url = os.environ.get("WECOM_WEBHOOK_URL", "").strip()
    if not url:
        return {"status": "skip", "reason": "未设置 WECOM_WEBHOOK_URL"}
    try:
        status, payload = http_json(
            url,
            {
                "msgtype": "text",
                "text": {"content": f"投资助理 Phase 0 测试 {int(time.time())}"},
            },
        )
        ok = status == 200 and isinstance(payload, dict) and payload.get("errcode") == 0
        return {"status": "pass" if ok else "fail", "http": status, "response": payload}
    except Exception as exc:
        return {"status": "fail", "error": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 0 保底推送渠道验证")
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()

    now = datetime.now(TZ)
    token = f"fina-max-phase0-{int(now.timestamp())}"
    title = "投资助理 Phase 0"
    body = f"保底推送验证 {token}"

    normal = run_osascript(body, title, "macOS 系统通知")
    minimal = run_osascript(body, title, "launchd 环境", minimal_env=True)
    # usernoted 写库有延迟，重试等待，避免把“还没写库”误判为“未投递”。
    record = None
    for _ in range(20):
        time.sleep(0.5)
        record = find_notification(token)
        if record and "rec_id" in record:
            break
    focus = focus_state()

    bark = check_bark()
    pushplus = check_pushplus()
    wecom = check_wecom()

    macos_ok = normal["returncode"] == 0 and minimal["returncode"] == 0
    record_ok = bool(record and "rec_id" in record)
    any_channel_ok = record_ok or any(
        channel.get("status") == "pass" for channel in (bark, pushplus, wecom)
    )

    result = {
        "checked_at": now.isoformat(timespec="seconds"),
        "token": token,
        "macos": {
            "normal": normal,
            "minimal_env": minimal,
            "command_ok": macos_ok,
            "notification_center_record": record,
            "record_found": record_ok,
        },
        "focus": focus,
        "bark": bark,
        "pushplus": pushplus,
        "wecom_webhook": wecom,
        "summary": {
            "command_ok": macos_ok,
            "record_found": record_ok,
            "any_channel_delivered_record": any_channel_ok,
            "display_confirmation": "未确认（可能有专注模式；需目视确认）",
        },
    }

    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"结果已写入：{args.json_out}")

    return 0 if any_channel_ok else 1


if __name__ == "__main__":
    sys.exit(main())
