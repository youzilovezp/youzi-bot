# 部署与备份恢复演练记录（T7）

> 环境：本机 Docker 29.10.1 / Compose v5.8.1。
> 演练时间：2026-12-17。
> 脚本：`scripts/backup.sh`、`scripts/restore.sh`。

---

## 1. 一键启动

```bash
cp .env.example .env     # 按需改端口/密码/飞书凭据
docker compose up -d     # 起 PostgreSQL + 后端 + 前端
docker compose ps        # 三个容器都应 healthy
```

实际结果（本次演练）：

| 容器 | 状态 | 端口 |
|---|---|---|
| `pmtool-db` | healthy | 55433 → 5432 |
| `pmtool-backend` | healthy | 18000 → 8000 |
| `pmtool-frontend` | healthy | 18080 → 80 |

验证：

| 检查 | 结果 |
|---|---|
| `curl http://127.0.0.1:18000/api/health` | `{"status":"ok"}` 200 |
| `curl http://127.0.0.1:18080/` | 200（index.html） |
| `curl http://127.0.0.1:18080/api/health` | 200（nginx 反代到 backend） |
| `curl http://127.0.0.1:18080/api/metrics/team`（无用户头） | 401（鉴权生效，DB 已连通） |

### 1.1 两个踩过的坑（已修）

1. **`postgres:18` 数据目录变了**：从 17 起镜像改用 `/var/lib/postgresql`（数据在子目录 `data/`），
   挂 `/var/lib/postgresql/data` 会启动失败并报 `unused mount/volume`。
   compose 里已改为 `pmtool_pgdata:/var/lib/postgresql`。
2. **8080 端口被本机 `xerj` 占用**：`xerj` 监听了 `localhost:8080`，
   导致前端请求被它接走返回 404。默认端口已改为 **18080**（后端 18000 / DB 55433）。
   这些端口都可用 `.env` 覆盖。

---

## 2. 备份

```bash
./scripts/backup.sh                      # 默认从 compose 容器 pmtool-db 导出
DATABASE_URL=... ./scripts/backup.sh     # 或直连数据库
```

脚本做的事：

1. `pg_dump --no-owner --no-privileges` → `gzip` → `backups/pmtool-<stamp>.sql.gz`；
2. **自校验**：文件非空、`gzip -t` 通过、解出行数 ≥ 10（否则删文件并退出 1，可接告警）；
3. 清理超过 `KEEP_DAYS`（默认 30）天的旧备份。

本次演练结果：

```
[backup] 从容器 pmtool-db 导出（库 pmtool）→ backups/pmtool-20261217-231314.sql.gz
[backup] 成功：8.0K，1082 行
```

---

## 3. 恢复演练（成功）

**原则**：演练不碰正式库，恢复到临时库 `pmtool_restore` 后比对行数。

```bash
# 1）先造一点真实感的数据（通过命令接口，不走裸 SQL）
#    3 个用户 / 1 项目 / 1 接手 / 1 轮验收提交 / 1 次打回 / 1 条问题

# 2）备份
./scripts/backup.sh

# 3）恢复到临时库（脚本默认拒绝覆盖，必须 CONFIRM_OVERWRITE=1）
RESTORE_DB=pmtool_restore CONFIRM_OVERWRITE=1 \
  ./scripts/restore.sh backups/pmtool-20261217-231314.sql.gz

# 4）比对行数
docker exec pmtool-db psql -U postgres -d pmtool         -t -A -c "..." > src.txt
docker exec pmtool-db psql -U postgres -d pmtool_restore -t -A -c "..." > dst.txt
diff src.txt dst.txt

# 5）清理演练库
docker exec pmtool-db psql -U postgres -c 'DROP DATABASE pmtool_restore;'
```

**比对结果（源库与恢复库逐表完全一致）**：

| 表 | 行数 |
|---|---|
| `users` | 3 |
| `projects` | 1 |
| `dev_assignments` | 1 |
| `test_rounds` | 1 |
| `rejections` | 1 |
| `follow_ups` | 1 |
| `follow_up_events` | 1 |
| `audit_logs` | 3 |
| `notification_outbox` | 2 |
| `saved_views` | 0 |

**恢复后的库结构也完整**：`alembic_version = 28280c9e8961`（head）、
两个不可变触发器 `trg_follow_ups_immutable` / `trg_rejections_immutable` 都在、
18 张表齐全。

---

## 4. 回滚动作（对应方案 7.2）

| 场景 | 动作 |
|---|---|
| 看板口径错 | 切回上一 `caliber_version`，旧口径重算；错误快照标作废 |
| 录入闭环出问题 | 关闭录入入口，导出 CSV/Excel 继续记，事后用导入命令补录 |
| 通知误发/轰炸 | 关 outbox 消费者（`OUTBOX_AUTOSTART=0`），改系统内待办 |
| 数据库迁移出错 | 迁前先备份（`scripts/backup.sh`）；回滚 = `scripts/restore.sh` + 切回上一版镜像 tag |
| 镜像同步出错（8.5） | 不影响主流程，`feishu_sync_state` 标失败下次重试；长期不可用则导出 CSV 兜底 |

---

## 5. 备份失败告警（落地方式）

`scripts/backup.sh` 任何校验失败都 `exit 1`。接告警有两种方式（部署时二选一）：

- **cron + 退出码**：`0 3 * * * cd /path && ./scripts/backup.sh || <报警命令>`
- **compose 里加一个 backup sidecar**（如需长期运行）。

本期只提供脚本与退出码约定，告警通道留给部署环境接（不同环境告警通道不同）。
