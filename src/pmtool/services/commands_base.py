"""命令层公共件：错误类型与通知 outbox 落库。

单独拆出来是因为 commands.py 与 commands_reject.py 都要用：
- 错误类型必须**同一个类**，否则一个模块 raise、另一个模块 catch 会漏
- outbox 的幂等键算法必须只有一份实现，否则两条路径算出不同的 key

（commands.py 与 commands_reject.py 若互相 import 会形成循环依赖，
所以公共件放这里，两边都依赖它。）
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from pmtool.models import NotificationOutbox


class CommandError(Exception):
    """命令层的业务错误。"""


class NotFound(CommandError):
    pass


# ---------------------------------------------------------------------------
# 通知 outbox（T4 会消费它；这里只负责落一条记录，不实际发送）
# ---------------------------------------------------------------------------
def enqueue_notice(
    session: Session,
    event_type: str,
    entity_id: str,
    payload: str,
) -> NotificationOutbox:
    """落一条通知 outbox。

    幂等键 = 事件类型 + 实体 id + 序号（序号按已有同键记录自增）。
    同一实体可能反复被复验（不通过 → 通过），所以序号不能写死。
    """
    prefix = f"{event_type}:{entity_id}:"
    existing = (
        session.query(NotificationOutbox)
        .filter(NotificationOutbox.idempotency_key.like(f"{prefix}%"))
        .count()
    )
    key = f"{prefix}{existing}"
    out = NotificationOutbox(
        event_type=event_type, idempotency_key=key, payload=payload, status="待发"
    )
    session.add(out)
    return out


__all__ = ["CommandError", "NotFound", "enqueue_notice"]
