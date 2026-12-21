"""后端启动入口：python -m pmtool

环境变量（先读 .env，再用真实环境变量覆盖）：
- DATABASE_URL（必填）
- FEISHU_MOCK=1 本地 mock；=0 用真实飞书（需 FEISHU_APP_ID/SECRET）
- OUTBOX_AUTOSTART=1 定时消费通知（默认开）
- HOST / PORT
"""

from __future__ import annotations

import os
from pathlib import Path

import uvicorn


def _load_env() -> None:
    """加载仓库根的 .env。

    为什么必须有这一步：.env 里写着 FEISHU_MOCK=0 和真实飞书凭据，但代码
    从来不读它，于是 os.environ.get("FEISHU_MOCK", "1") 永远拿到默认的
    "1" —— 后端一直跑在 mock 登录上，而配置看起来却是「真实飞书」。
    这就是「明明配了真实飞书，登录却还是 mock」的根因。

    真实环境变量优先于 .env（override=False），不覆盖已设置的值。
    """
    env_path = Path(__file__).resolve().parents[2] / ".env"
    if not env_path.exists():
        return
    try:
        from dotenv import load_dotenv
    except ImportError:  # 没装 python-dotenv 也不该拦住启动
        return
    load_dotenv(env_path, override=False)


def main() -> None:
    _load_env()
    uvicorn.run(
        "pmtool.api.app:app",
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8000")),
        log_level=os.environ.get("LOG_LEVEL", "info"),
    )


if __name__ == "__main__":
    main()
