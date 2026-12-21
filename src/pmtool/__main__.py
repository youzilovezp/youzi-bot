"""后端启动入口：python -m pmtool

环境变量（先读 .env，再用真实环境变量覆盖）：
- DATABASE_URL（必填）
- FEISHU_MOCK=1 本地 mock；=0 用真实飞书（需 FEISHU_APP_ID/SECRET）
- OUTBOX_AUTOSTART=1 定时消费通知（默认开）
- HOST / PORT
"""

from __future__ import annotations

import os

import uvicorn

from pmtool.config import load_env


def main() -> None:
    # .env 的加载点在 pmtool.config（装配应用时也会加载），这里再调一次是幂等的。
    load_env()
    uvicorn.run(
        "pmtool.api.app:app",
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8000")),
        log_level=os.environ.get("LOG_LEVEL", "info"),
    )


if __name__ == "__main__":
    main()
