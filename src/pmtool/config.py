"""后端配置加载：仓库根的 .env。

为什么单独一个模块：`.env` 必须被**所有**启动路径读到，而不只是
`python -m pmtool` 那一条。

之前加载逻辑只写在 `__main__.py` 的 `main()` 里，于是：

| 启动方式 | 读到 .env 吗 | 后果 |
|---|---|---|
| `python -m pmtool` | 是 | 真实环境变量生效 |
| `uvicorn pmtool.api.app:app` | **否** | `FEISHU_MOCK` 拿默认值 `1` → 跑 mock 登录 |
| `scripts/ui_full_reset.sh` 起的后端 | **否** | 同上 |

而 `scripts/ui_full_reset.sh` 与隔离验证脚本起的后端用的正是
`uvicorn pmtool.api.app:app`。结果就是：同一份 `.env`、同一份代码，
两种启动方式得到**相反的登录模式** —— 配了真实飞书凭据却跑 mock，
或者反过来。这正是「明明配了真实飞书，登录却还是 mock」的根因。

所以加载点放在**装配应用的地方**（`api/app.py`）而不是某个入口脚本：
入口有若干条，装配只有一处。`__main__.py` 也保留调用（幂等，重复调用无副作用）。

真实环境变量优先于 `.env`（`override=False`）：命令行与 CI 注入的变量
不会被仓库里的文件盖掉。
"""

from __future__ import annotations

from pathlib import Path

_ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


def load_env() -> None:
    """加载仓库根的 `.env`（已设置的环境变量优先）。

    没装 python-dotenv 时静默跳过 —— 不该因为缺一个可选依赖就起不来。
    """
    if not _ENV_PATH.exists():
        return
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(_ENV_PATH, override=False)


__all__ = ["load_env"]
