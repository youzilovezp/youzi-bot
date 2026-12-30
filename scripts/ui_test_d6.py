#!/usr/bin/env python3
"""D6 实测：停留天数阈值基准 + 打回表单原因分类/详情 + 判通过确认框说明。"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from playwright.sync_api import sync_playwright
from ui_browser import launch_browser  # noqa: E402

import ui_testkit as M

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5273")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def shift_project_created_at(project_id, days):
    """把项目创建时间拨回 N 天 → 它成为「停留 N 天」的项目。

    选 project2 是因为它没有轮次/进展（_last_activity 只剩 created_at），
    也没有 P0/P1 与逾期里程碑 —— 是一个纯「停滞」样本。

    为什么用原生 SQL 而不是 ORM 赋值：`Project.created_at` 带
    `server_default=func.now()`，新行的值由数据库在 INSERT 时生成。
    之后 `p.created_at = ...; s.commit()` 在同一 session 里往往仍按
    INSERT 语义处理，改不动已落库的值 —— 表现是「改库脚本打印 ok，
    但查出来 age_days 还是 0」，测试随后就找不到「停滞」那个项目。
    直接 UPDATE 最稳。
    """
    code = (
        "import sys; sys.path.insert(0, 'src');"
        "from datetime import datetime, timedelta, timezone;"
        "from sqlalchemy import text;"
        "from pmtool.db import make_engine, make_session_factory;"
        "import os;"
        "f = make_session_factory(make_engine(os.environ['DATABASE_URL']));"
        "s = f();"
        "ts = datetime.now(timezone.utc) - timedelta(days=%d);" % days
        + "n = s.execute(text('UPDATE projects SET created_at = :ts WHERE id = :id'),"
        " {'ts': ts, 'id': %r}).rowcount;" % project_id
        + "s.commit(); s.close();"
        "print('shifted', n)"
    )
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"改库失败：{r.stderr[-400:]}")
    if "shifted 1" not in r.stdout:
        raise SystemExit(f"改库没生效：{r.stdout.strip()} {r.stderr[-200:]}")


def main():
    seed = json.load(open(M.seed_path()))
    proj = seed["project"]
    proj2 = seed["project2"]

    with sync_playwright() as p:
        b = launch_browser(p)
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text[:120]) if m.type == "error" else None)

        # ================= A. 停留天数阈值基准 =================
        shift_project_created_at(proj2, 20)

        M.as_user(pg, "admin", "/projects")
        pg.wait_for_timeout(600)

        main_txt = pg.locator("main").inner_text()
        M.ok(
            "14 天" in main_txt and "停滞" in main_txt,
            "筛选条下写明阈值基准（14 天）",
        )

        stalled_rows = pg.locator(".vxe-body--row", has_text="停滞")
        M.ok(
            stalled_rows.count() == 1,
            f"只有超阈值的那个项目标「停滞」（{stalled_rows.count()} 行）",
        )
        M.ok(
            stalled_rows.count() == 1 and "20 天 · 停滞" in stalled_rows.first.inner_text(),
            f"停留天数旁标「停滞」（{stalled_rows.first.inner_text()[:50] if stalled_rows.count() else ''}）",
        )

        # 风险口径不再是筛选条下拉（筛选条只有 项目名称 / 负责人 / 空间）：
        # 快捷入口是顶部 KPI 卡「有风险的」，它写 risk=any；risk=stalled 仍走 URL。
        M.ok(
            pg.locator('[aria-label="风险筛选"]').count() == 0,
            "筛选条没有风险下拉（只留 项目名称 / 负责人 / 空间）",
        )
        pg.goto(f"{UI}/projects?risk=stalled", wait_until="networkidle")
        pg.wait_for_timeout(700)
        M.ok(
            pg.locator(".vxe-body--row").count() == 1,
            f"risk=stalled 筛出 1 行（{pg.locator('.vxe-body--row').count()}）",
        )

        # 「任一风险」补齐滞留天数（原来只覆盖 P0/P1 与逾期里程碑）
        pg.goto(f"{UI}/projects", wait_until="networkidle")
        pg.wait_for_timeout(600)
        pg.locator(".yz-kpi", has_text="有风险的").click()
        pg.wait_for_timeout(700)
        body_txt = pg.locator("main").inner_text()
        M.ok("risk=any" in pg.url, f"KPI「有风险的」写 risk=any（{pg.url}）")
        M.ok("停滞" in body_txt, "「任一风险」现在覆盖停滞项目")

        # 概览页停留天数卡片同样标「停滞」+ 写明基准
        pg.goto(f"{UI}/projects/{proj2}?tab=overview")
        pg.wait_for_timeout(900)
        otxt = pg.locator("main").inner_text()
        M.ok("停滞" in otxt, "概览页停留天数卡片标「停滞」")
        # 阈值基准写在项目列表页（超过 N 天没动静算「停滞」），
        # 概览页只给数字与「停滞」标记。
        # 概览页的 stay_days 要等于 20 天（种子把 created_at 往前挪了 20 天）。
        # 停留天数是一个裸数字（不是「20 天」这种带单位的写法）
        M.ok("停留天数" in otxt and "停滞" in otxt and "20" in otxt,
             f"概览页给出停留天数并标「停滞」（{otxt[:120]}）")

        # 阈值基准写在项目列表页的说明里（不在概览页）
        pg.goto(f"{UI}/projects")
        pg.wait_for_timeout(1000)
        lst_txt = pg.locator("main").inner_text()
        M.ok("14 天" in lst_txt, "项目列表页写明停滞阈值基准（14 天）")

        # ================= B. 判通过确认框（范围 + 纠错边界 + 出路） =================
        M.as_user(pg, "qa", "/acceptance")
        # 验收页是异步拉轮次表，800ms 有时不够（表格还没渲染出来就点按钮）
        pg.wait_for_selector('.vxe-body--row button:has-text("判通过")', timeout=15000)
        pg.locator('.vxe-body--row button:has-text("判通过")').first.click()
        pg.wait_for_timeout(600)
        dlg = pg.locator('[role=alertdialog]')
        M.ok(dlg.count() == 1, "判通过弹出确认框")
        dtext = dlg.inner_text() if dlg.count() else ""
        # 确认框文案：「本轮不能再打回」/「修改记录改不了这一轮的通过结论」
        M.ok("本轮不能再打回" in dtext, "确认框写明不可再打回")
        M.ok("本轮不能再打回" in dtext, "确认框说明范围：这一轮不能再打回")
        M.ok("改不了这一轮的通过结论" in dtext, "确认框说明改记录的边界（改不了这一轮的通过结论）")
        M.ok("新一轮" in dtext, "确认框给出出路（重新提交新一轮验收）")
        if dlg.count():
            dlg.locator('button:has-text("取消")').click()
            pg.wait_for_timeout(400)
        rounds = M.api(f"/api/projects/{proj}/rounds", "qa")
        rnd = next((r for r in rounds if r["id"] == seed["round_pending"]), None)
        M.ok(rnd is not None and rnd["result"] == "待验收", "点取消后轮次仍是待验收")

        # 项目详情页已经没有「验收轮次」Tab 了（只剩概览与需求），
        # 轮次表在验收页 —— 上面已经验过同一份文案。
        # 这里改成验「老链接归一到概览」，不再找一个已经不存在的 Tab。
        pg.goto(f"{UI}/projects/{proj}?tab=rounds")
        pg.wait_for_timeout(1200)
        M.ok("tab=overview" in pg.url,
             f"项目详情的老链接 ?tab=rounds 归一到概览（{pg.url}）")

        # ================= C. 判打回：原因分类 + 每条问题的详情 =================
        pg.goto(f"{UI}/acceptance")
        pg.wait_for_timeout(900)
        pg.locator('.vxe-body--row button:has-text("判打回")').first.click()
        pg.wait_for_timeout(700)
        M.ok(pg.locator('[role=dialog]').count() == 1, "判打回弹窗打开")
        # naive-ui 的 n-select 会把 aria-label 同时挂在外层 div 和内部 input 上，
        # 所以用 div.yz-select__trigger 限定，只命中外层那个。
        M.ok(pg.locator('[role="dialog"] [role="combobox"][aria-label="打回原因分类"]').count() == 1,
             "表单有「打回原因分类」")
        M.ok(pg.locator("#issue-detail-0").count() == 1, "每条问题有「详情」输入")

        pg.locator("#reject-summary").fill("D6-打回摘要")
        pg.locator("#issue-title-0").fill("D6-问题一")
        pg.locator("#issue-detail-0").fill("复现：进入设置页后白屏")
        pg.locator('[role="dialog"] [role="combobox"][aria-label="打回原因分类"]').click()
        pg.wait_for_timeout(400)
        pg.locator('[role="option"]:has-text("功能缺陷")').first.click()
        pg.wait_for_timeout(300)
        pg.locator(
            '[role="dialog"] button:has-text("打回并生成工单"), [role="dialog"] button:has-text("提交打回")'
        ).click()
        pg.wait_for_timeout(1800)
        M.ok(pg.locator('[role=dialog]').count() == 0, "提交打回后弹窗关闭")

        fus = M.api(f"/api/follow-ups?project_id={proj}", "qa")
        fu = next((f for f in fus if f["title"] == "D6-问题一"), None)
        M.ok(fu is not None, "打回生成的问题落库")
        M.ok(
            fu is not None and fu.get("detail") == "复现：进入设置页后白屏",
            f"issue detail 落库（{fu.get('detail') if fu else None}）",
        )
        rejs = M.api(f"/api/rejections?project_id={proj}", "qa")
        M.ok(
            any(r.get("reason_category") == "功能缺陷" for r in rejs),
            "rejection.reason_category 落库（功能缺陷）",
        )

        # 401/403 是登录前时序，不算运行时错误
        real = [e for e in errs if "401" not in e and "403" not in e]
        M.ok(not real, f"无控制台错误（{real[:2]}）")
        b.close()

    print(f"\n通过 {len(M.passed)} 项，失败 {len(M.failed)} 项")
    for x in M.failed:
        print("  -", x)
    sys.exit(1 if M.failed else 0)


if __name__ == "__main__":
    main()
