#!/usr/bin/env python3
"""首次部署示例数据种子：空间 / 项目 / 看板 / 表格 / 需求 / 缺陷 / 看板卡片 / 里程碑。

和 `python -m pmtool` 首次启动自动写的示例数据是同一份实现
（`pmtool.services.sample_data.seed_sample_data`）—— 这里给两种场景用：
1. 手工对某个库补写示例数据（空库才会写，已有业务数据会跳过）；
2. 隔离验证的种子脚本：
       PMTOOL_SEED_SCRIPT=seed_sample_data.py bash scripts/ui_verify_isolated.sh ui_sample_data_test.py

同时把默认账号表写进种子 JSON（ui_testkit 登录用）。
"""

from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from pmtool.db import make_engine, make_session_factory  # noqa: E402
from pmtool.dsn import database_url  # noqa: E402
from pmtool.services import sample_data  # noqa: E402

# 与迁移 e7f8a9b0c1d2 的四个默认账号一致（密码都是 admin）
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
        summary = sample_data.seed_sample_data(s)
        s.commit()
    finally:
        s.close()
    if summary is None:
        print("已有业务数据（或默认账号缺失），没有写入示例数据")
    else:
        print(json.dumps(summary, ensure_ascii=False, indent=2))

    seed_file = os.environ.get(
        "PMTOOL_SEED_FILE", os.path.join(ROOT, "backups", "sample_data_seed.json")
    )
    os.makedirs(os.path.dirname(seed_file), exist_ok=True)
    with open(seed_file, "w") as f:
        json.dump(
            {
                "accounts": ACCOUNTS,
                "sample": summary,
                "note": "默认示例数据种子：空间/项目/看板/表格/需求/缺陷/卡片/里程碑",
            },
            f,
            ensure_ascii=False,
            indent=2,
        )
    print(f"种子文件：{seed_file}")


if __name__ == "__main__":
    main()
