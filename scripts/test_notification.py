#!/usr/bin/env python3
"""发送并验证一条 macOS 通知。

用途：确认通知权限、专注模式、通知中心登记是否正常。
只读通知中心数据库，不修改系统设置。
"""

from __future__ import annotations

import argparse
import json
import os
import plistlib
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

from investment_assistant.messaging.macos import MacOSNotifier  # noqa: E402
from investment_assistant.timeutil import now  # noqa: E402

NOTIFICATION_DB = Path(
    os.path.expanduser("~/Library/Group Containers/group.com.apple.usernoted/db2/db")
)
DND_ASSERTIONS = Path(os.path.expanduser("~/Library/DoNotDisturb/DB/Assertions.json"))


def find_notification(token: str) -> dict | None:
    if not NOTIFICATION_DB.exists():
        return None
    try:
        connection = sqlite3.connect(f"file:{NOTIFICATION_DB}?mode=ro", uri=True, timeout=5)
        rows = connection.execute(
            """
            SELECT r.rec_id, a.identifier, r.presented, r.data
            FROM record r JOIN app a ON a.app_id = r.app_id
            ORDER BY r.rec_id DESC LIMIT 80
            """
        ).fetchall()
        connection.close()
    except Exception:
        return None
    for rec_id, identifier, presented, data in rows:
        try:
            payload = plistlib.loads(data)
        except Exception:
            continue
        body = str(payload.get("req", {}).get("body") or "")
        if token in body:
            return {
                "rec_id": rec_id,
                "app": identifier,
                "presented": presented,
                "body": body,
            }
    return None


def focus_assertions() -> list[dict]:
    if not DND_ASSERTIONS.exists():
        return []
    try:
        data = json.loads(DND_ASSERTIONS.read_text(encoding="utf-8"))
    except Exception:
        return []
    assertions = []
    for record in data.get("data", []):
        for item in record.get("storeAssertionRecords", []):
            details = item.get("assertionDetails", {})
            assertions.append(
                {
                    "mode": details.get("assertionDetailsModeIdentifier"),
                    "started": item.get("assertionStartDateTimestamp"),
                    "lifetime": details.get("assertionDetailsLifetime", {}).get(
                        "assertionDetailsLifetimeType"
                    ),
                }
            )
    return assertions


def main() -> int:
    parser = argparse.ArgumentParser(description="测试 macOS 通知")
    parser.add_argument("--title", default="投资助理通知测试")
    parser.add_argument("--sound", default=None)
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args()

    token = f"fina-max-notify-{int(now().timestamp())}"
    message = f"通知验证 {token}"
    result = MacOSNotifier(sound=args.sound).send(args.title, message)

    record = None
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        record = find_notification(token)
        if record:
            break
        time.sleep(0.5)

    payload = {
        "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "token": token,
        "sent": {"success": result.success, "channel": result.channel, "error": result.error},
        "notification_center_record": record,
        "focus_assertions": focus_assertions(),
        "hint": (
            "如果 sent.success=true 但看不到横幅：检查 系统设置 -> 通知 -> 脚本编辑器 允许通知，"
            "并关闭专注模式；若记录存在但 presented=0，通常是专注模式静默。"
        ),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if record else 1


if __name__ == "__main__":
    raise SystemExit(main())
