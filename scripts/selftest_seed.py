#!/usr/bin/env python3
"""T8 自测数据种子：在 compose 后端容器里建用户/项目/指派，输出 ID 给 e2e 脚本用。

在宿主跑（会调 docker compose exec）：
    python scripts/selftest_seed.py

白名单用户由 PM 预录（本期无建人接口），所以这里直接用模型写库。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid

COMPOSE_SERVICE = os.environ.get("COMPOSE_SERVICE", "backend")

SEED_CODE = r"""
import json, uuid
from datetime import datetime, timezone
from pmtool.db import make_engine, make_session_factory
from pmtool.models import DevAssignment, Project, User
from pmtool.services.passwords import hash_password

S = make_session_factory(make_engine())
s = S()
tag = uuid.uuid4().hex[:6]
# 账号密码：X-User-Id 旁路已删除，自测脚本只能走真实登录
pm = User(feishu_open_id=f"ou_e2e_pm_{tag}", name="张敏", role="product",
          username=f"e2epm{tag}", password_hash=hash_password("e2e123456"))
dev = User(feishu_open_id=f"ou_e2e_dev_{tag}", name="李四", role="dev",
           username=f"e2edev{tag}", password_hash=hash_password("e2e123456"))
qa = User(feishu_open_id=f"ou_e2e_qa_{tag}", name="王芳", role="qa",
          username=f"e2eqa{tag}", password_hash=hash_password("e2e123456"))
lead = User(feishu_open_id=f"ou_e2e_lead_{tag}", name="李总", role="admin",
            username=f"e2elead{tag}", password_hash=hash_password("e2e123456"))
s.add_all([pm, dev, qa, lead]); s.flush()

proj = Project(name=f"E2E 自测项目 {tag}", pm_id=pm.id)
s.add(proj); s.flush()
asg = DevAssignment(
    project_id=proj.id, dev_id=dev.id, role="主责",
    assigned_at=datetime.now(timezone.utc),
)
s.add(asg); s.commit()

print("__E2E_IDS__" + json.dumps({
    "E2E_PM_ID": pm.id, "E2E_DEV_ID": dev.id, "E2E_QA_ID": qa.id,
    "E2E_LEAD_ID": lead.id, "E2E_PROJECT_ID": proj.id, "E2E_ASSIGNMENT_ID": asg.id,
    "E2E_PM_USERNAME": pm.username, "E2E_DEV_USERNAME": dev.username,
    "E2E_QA_USERNAME": qa.username, "E2E_LEAD_USERNAME": lead.username,
    "E2E_PASSWORD": "e2e123456",
}))
s.close()
"""


def seed() -> dict:
    """在 compose 后端容器里建一套全新的人/项目/指派，返回 IDs。"""
    proc = subprocess.run(
        ["docker", "compose", "exec", "-T", COMPOSE_SERVICE, "python", "-c", SEED_CODE],
        capture_output=True,
        text=True,
        check=True,
    )
    for line in proc.stdout.splitlines():
        if line.startswith("__E2E_IDS__"):
            return json.loads(line[len("__E2E_IDS__") :])
    raise SystemExit(f"未找到 ID 输出:\n{proc.stdout}\n{proc.stderr}")


def main() -> None:
    ids = seed()
    print("已建种子数据（每次运行全新）：")
    for k, v in ids.items():
        print(f"export {k}={v}")
    out = os.path.join(os.path.dirname(__file__), "..", "backups", "e2e_ids.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        json.dump(ids, f)


if __name__ == "__main__":
    main()
