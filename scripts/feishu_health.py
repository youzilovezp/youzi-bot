#!/usr/bin/env python3
"""飞书接入自检：一次看清「凭据 / 权限 / 机器人能力 / 真发一条」。

为什么要有这个脚本：飞书的报错分散在三处 ——
凭据错是换 token 失败、权限没批是 99991672、机器人能力没开是 230006 / 11205、
收件人不在可用范围是 230013。排障时每次手动拼 curl 太慢，这个脚本一次问清楚。

用法：
    set -a && . ./.env && set +a
    .venv/bin/python scripts/feishu_health.py              # 自检配置 + 列出可测的人
    .venv/bin/python scripts/feishu_health.py 孙华袖        # 给这个人真发一条
    .venv/bin/python scripts/feishu_health.py ou_xxxxxxx    # 或直接给 open_id 发

注意：带参数会**真发消息**（有外部副作用），不带参数只做只读探测。
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pmtool.services import notify  # noqa: E402


def _list_candidates() -> list[tuple[str, str, str]]:
    """列出本地库里可能能收通知的人（名字 / 角色 / open_id）。

    通讯录权限没批时，API 查不到 open_id，只能看本地库。
    """
    from pmtool.db import make_engine, make_session_factory, session_scope
    from pmtool.models import User

    rows: list[tuple[str, str, str]] = []
    try:
        factory = make_session_factory(make_engine())
        with session_scope(factory) as db:
            for u in db.query(User).order_by(User.name).all():
                rows.append((u.name, u.role, u.feishu_open_id or ""))
    except Exception as exc:  # 库没起 / 没迁移时不该让体检脚本崩掉
        print(f"（读本地用户库失败：{exc}）")
    return rows

def _resolve(target: str) -> tuple[str | None, str]:
    """把参数解析成 (open_id, 展示名)。支持姓名、用户名、open_id。"""
    rows = _list_candidates()
    for name, _role, oid in rows:
        if target in (name, oid) and oid:
            return oid, name
    # 没匹配到有 open_id 的人：看看是不是人名但没填 open_id
    for name, _role, oid in rows:
        if target == name:
            return None, name
    # 当作 open_id 直接用
    if target.startswith("ou_"):
        return target, target
    return None, target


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

    # 飞书 OAuth 登录（备选登录方式）：回调地址要在飞书后台登记
    redirect_uri = os.environ.get("FEISHU_REDIRECT_URI", "").strip()
    if not redirect_uri:
        redirect_uri = (
            f"{os.environ.get('PUBLIC_BASE_URL', 'http://127.0.0.1:18000').rstrip('/')}"
            "/api/auth/feishu/callback"
        )
    oauth = notify.check_oauth(redirect_uri)
    print(f"飞书 OAuth 登录     : {'就绪' if oauth.ready else '未就绪'}")
    if not oauth.ready:
        print(f"    回调地址      : {oauth.redirect_uri}")
        print(f"    原因          : {oauth.reason}")
        print("    控制台要做的事：开发者后台 → 应用 → 你的应用 → 安全设置 →")
        print("      「重定向 URL」→ 添加上面这个地址 → 保存")
    print()

    if not health.message_ready:
        print("待处理：")
        for p in health.problems:
            print(f"  - {p}")
        print()
        print("控制台要做的事（开发者后台 → 应用 → 你的应用）：")
        print("  1. 左侧「应用功能 / 添加应用能力」→ 机器人 →「添加能力」")
        print("  2. 应用发布 → 版本管理与发布 → 创建版本 → 发布")
        print("     （版本的可用范围要包含收到通知的同事，否则报 230013）")
        return 1

    # 配置全通 → 看能发给谁
    print("=== 可测试的人（本地库里填了 open_id 的）===")
    rows = _list_candidates()
    candidates = [(n, o) for n, _r, o in rows if o]
    if candidates:
        for name, oid in candidates:
            print(f"  {name:<8} {oid}")
    else:
        print("  （没有。通讯录权限没批，API 查不到 open_id，要手工填 users.feishu_open_id）")
    print()

    if len(sys.argv) < 2:
        print("下一步：把上面某个人的名字或 open_id 当参数传进来，真发一条：")
        print("  .venv/bin/python scripts/feishu_health.py <姓名或 open_id>")
        print()
        print("（机器人自己不在可用范围内是正常的 —— 机器人不是成员，")
        print("  所以拿机器人自测一定报 230013，那不代表配置有问题。）")
        return 0

    target = sys.argv[1]
    open_id, label = _resolve(target)
    if not open_id:
        print(f"找不到 {label} 的 open_id。")
        print("通讯录权限没批时 API 查不到，只能手工填：")
        print("  飞书客户端 → 成员资料卡 → 「更多」→「复制 open_id」")
        print("然后更新 users 表的 feishu_open_id 字段。")
        return 1

    probe = notify.probe_send(
        open_id, "you.zi 自检", "这是一条接入自检消息（可忽略）。"
    )
    if probe.ok:
        print(f"发送自测（发给 {label}）：成功，message_id={probe.message_id}")
        print(f"{label} 的飞书里应该能收到这条消息。")
        return 0

    print(f"发送自测（发给 {label}）：失败")
    print(f"  错误码：{probe.code}")
    print(f"  原因  ：{probe.reason}")
    print()
    if probe.code == 230013:
        print("这是**可用范围**问题，不是代码问题：")
        print("  应用发布 → 版本管理与发布 → 创建版本 → 把该成员加进「可用范围」→ 发布")
        print("  （管理员也可能在管理后台把该成员设为禁用成员）")
    return 1


if __name__ == "__main__":
    sys.exit(main())
