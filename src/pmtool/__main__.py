"""后端启动入口：python -m pmtool

环境变量：
- DATABASE_URL（必填）
- FEISHU_MOCK=1 本地 mock；=0 用真实飞书（需 FEISHU_APP_ID/SECRET）
- OUTBOX_AUTOSTART=1 定时消费通知（默认开）
- HOST / PORT
"""

from __future__ import annotations

import os

import uvicorn


def main() -> None:
    uvicorn.run(
        "pmtool.api.app:app",
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8000")),
        log_level=os.environ.get("LOG_LEVEL", "info"),
    )


if __name__ == "__main__":
    main()
