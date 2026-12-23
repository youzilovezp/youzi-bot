"""零业务数据种子：只导出迁移自带账号，绝不预造任何项目/需求/里程碑/工单/缺陷/轮次。

为什么需要它：既有 UI 种子（ui_full_seed.py / ui_seed.py）会在 Python 里直接 ORM 写入
项目、里程碑、进展流水、验收轮次、缺陷。那样回归脚本测到的只是「改已存在的数据」，
测不到真人「空库从零开始用界面把业务跑起来」的过程 —— 曾因此漏掉：
- 管理员建项目不选负责人 → pm_id 为 NULL，列表显示「—」；
- 项目列表、空间页、概览各算各的，入口藏在折叠面板或只有接口没有界面；
- 缺陷、工单与项目健康度互不相通。

用法（隔离验证器会自动调用）：
    PMTOOL_SEED_SCRIPT=ui_zero_seed.py scripts/ui_verify_isolated.sh <回归脚本>.py
种子只把迁移自带账号（admin / sunhuaxiu / xiaoquer / zhaoyuchun，密码均 admin）
写进种子 JSON 的 accounts 字段，并断言当前库没有任何项目、缺陷、轮次。
"""

from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from sqlalchemy import text  # noqa: E402

from pmtool.db import make_engine, make_session_factory  # noqa: E402
from pmtool.dsn import database_url  # noqa: E402

ACCOUNTS = {
    "admin": {"username": "admin", "password": "admin"},
    "pm": {"username": "sunhuaxiu", "password": "admin"},
    "dev": {"username": "xiaoquer", "password": "admin"},
    "qa": {"username": "zhaoyuchun", "password": "admin"},
}


def main() -> None:
    factory = make_session_factory(make_engine(database_url()))
    s = factory()
    try:
        for table in ("projects", "milestones", "test_rounds", "follow_ups", "defects"):
            n = s.execute(text(f"SELECT count(*) FROM {table}")).scalar()
            if n:
                raise SystemExit(
                    f"零业务种子要求 {table} 为空，实际已有 {n} 行；请换全新库或先重建库。"
                )
        for key, acc in ACCOUNTS.items():
            row = s.execute(
                text("SELECT id, role FROM users WHERE username = :u"),
                {"u": acc["username"]},
            ).first()
            if row is None:
                raise SystemExit(f"迁移自带账号 {acc['username']} 不存在（先跑 alembic upgrade head）")
    finally:
        s.close()

    out = {
        "accounts": ACCOUNTS,
        "note": "仅含迁移自带账号；所有项目/需求/里程碑/工单/缺陷/轮次由 UI 回归脚本在浏览器里从零创建",
    }
    seed_file = os.environ.get(
        "PMTOOL_SEED_FILE", os.path.join(ROOT, "backups", "ui_zero_seed.json")
    )
    os.makedirs(os.path.dirname(seed_file), exist_ok=True)
    with open(seed_file, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"零业务种子就绪：0 个项目 / 0 个缺陷 / 0 个轮次，账号表写入 {seed_file}")


if __name__ == "__main__":
    main()
