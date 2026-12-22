"""定时消费 notification_outbox（指派通知的私聊投递）。

单机 MVP 用 APScheduler 进程内调度；多实例部署时用外部调度或分布式锁。
- 消费间隔读环境变量 OUTBOX_INTERVAL_SECONDS（默认 30 秒）。
- 2026-12：验收 SLA 超时扫描连同它的通知一起删了 —— 通知只在指派时发。
"""

from __future__ import annotations

import os

from apscheduler.schedulers.background import BackgroundScheduler

from pmtool.db import make_engine, make_session_factory, session_scope
from pmtool.services import notify

_scheduler: BackgroundScheduler | None = None


def run_once(session_factory=None, notifier=None) -> notify.DispatchReport:
    """跑一轮 outbox 消费（测试与定时任务都走这里）。"""
    factory = session_factory or make_session_factory(make_engine())
    notifier = notifier or notify.build_notifier()
    with session_scope(factory) as session:
        return notify.dispatch_outbox(session, notifier)


def start(session_factory=None) -> BackgroundScheduler:
    global _scheduler
    if _scheduler is not None:
        return _scheduler
    interval = int(os.environ.get("OUTBOX_INTERVAL_SECONDS", "30"))
    scheduler = BackgroundScheduler(timezone="UTC")
    notifier = notify.build_notifier()
    scheduler.add_job(
        lambda: run_once(session_factory, notifier),
        "interval",
        seconds=interval,
        id="outbox-dispatch",
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    _scheduler = scheduler
    return scheduler


def shutdown() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
