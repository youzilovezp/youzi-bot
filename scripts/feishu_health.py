#!/usr/bin/env python3
"""飞书接入自检：一次看清「凭据 / 权限 / 机器人能力」能不能发真消息。

为什么要有这个脚本：飞书的报错分散在三处 ——
凭据错是换 token 失败、权限没批是 99991672、机器人能力没开是 230006 / 11205。
排障时每次手动拼 curl 太慢，这个脚本一次问清楚。

用法：
    set -a && . ./.env && set +a
    .venv/bin/python scripts/feishu_health.py

只读探测，不发任何消息（发消息是有外部副作用的动作，不该由体检脚本触发）。
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pmtool.services import notify  # noqa: E402


def main() -> int:
    if os.environ.get("FEISHU_MOCK", "1") == "1":
        print("FEISHU_MOCK=1：当前是 mock 模式，通知只落库不真发。")
        print("要真发：设 FEISHU_MOCK=0 并填 FEISHU_APP_ID / FEISHU_APP_SECRET")
        print()

    health = notify.check_health()

    print("=== 飞书接入自检 ===")
    print(f"凭据（换 token）    : {'通过' if health.token_ok else '失败'}")
    print(f"已授权 API 权限      : {', '.join(health.scopes) or '（无）'}")
    print(f"机器人能力          : {'已生效' if health.bot_ready else '未生效'}")
    if health.bot_name:
        print(f"机器人名称          : {health.bot_name}")
    if health.bot_open_id:
        print(f"机器人 open_id      : {health.bot_open_id}")
    print(f"能否发真消息        : {'可以' if health.message_ready else '还不能'}")
    print()

    # 真发一条：配置齐全 ≠ 收件人可达（可用范围没包含对方会报 230013）
    target = sys.argv[1] if len(sys.argv) > 1 else health.bot_open_id
    if target:
        probe = notify.probe_send(
            target, "you.zi 自检", "这是一条接入自检消息（可忽略）。"
        )
        label = "机器人自己" if target == health.bot_open_id else target
        if probe.ok:
            print(f"发送自测（发给 {label}）：成功，message_id={probe.message_id}")
            print("对方飞书里应该能收到这条消息。")
            return 0
        print(f"发送自测（发给 {label}）：失败")
        print(f"  错误码：{probe.code}")
        print(f"  原因  ：{probe.reason}")
        print()
        if probe.code == 230013:
            print("这是**可用范围**问题，不是代码问题：")
            print("  应用发布 → 版本管理与发布 → 创建版本 → 把该成员加进「可用范围」→ 发布")
            print("  （管理员也可能在管理后台把该成员设为禁用成员）")
        print()
        return 1

    print("待处理：")
    for p in health.problems:
        print(f"  - {p}")
    print()
    print("控制台要做的事（开发者后台 → 应用 → 你的应用）：")
    print("  1. 左侧「应用功能 / 添加应用能力」→ 机器人 →「添加能力」")
    print("  2. 应用发布 → 版本管理与发布 → 创建版本 → 发布")
    print("     （版本的可用范围要包含收到通知的同事，否则报 230013）")
    return 1


if __name__ == "__main__":
    sys.exit(main())
