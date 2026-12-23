"""后端启动入口：python -m pmtool

环境变量（先读 .env，再用真实环境变量覆盖）：
- DATABASE_URL（必填）
- FEISHU_MOCK=1 本地 mock；=0 用真实飞书（需 FEISHU_APP_ID/SECRET）
- OUTBOX_AUTOSTART=1 定时消费通知（默认开）
- HOST / PORT
- PMTOOL_SEED_SAMPLE=0 首次启动不写示例数据（默认会写，见 _seed_sample_data_once）
"""

from __future__ import annotations

import os

import uvicorn

from pmtool.config import load_env


def _seed_sample_data_once() -> None:
    """首次启动（空库）写入一套示例数据：空间 / 项目 / 看板 / 需求 / 缺陷 / 表格。

    只在库里还没有任何业务数据时写一次（已有数据就跳过，不覆盖真实数据）；
    写不进去（表还没迁移 / 连不上库）也不挡服务启动。
    """
    if os.environ.get("PMTOOL_SEED_SAMPLE", "1") == "0":
        return
    try:
        from pmtool.db import make_engine, make_session_factory, session_scope
        from pmtool.services import sample_data

        factory = make_session_factory(make_engine())
        with session_scope(factory) as session:
            summary = sample_data.seed_sample_data(session)
        if summary:
            print(
                f"[pmtool] 首次启动：已写入示例数据（空间「{summary['space']}」/"
                f" 项目「{summary['project']}」）",
                flush=True,
            )
    except Exception as exc:  # noqa: BLE001 —— 示例数据不是启动前提，失败只提示不挡启动
        print(f"[pmtool] 跳过示例数据初始化：{exc}", flush=True)


def main() -> None:
    # .env 的加载点在 pmtool.config（装配应用时也会加载），这里再调一次是幂等的。
    load_env()
    _seed_sample_data_once()
    uvicorn.run(
        "pmtool.api.app:app",
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8000")),
        log_level=os.environ.get("LOG_LEVEL", "info"),
    )


if __name__ == "__main__":
    main()
