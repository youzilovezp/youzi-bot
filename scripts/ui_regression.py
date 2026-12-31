#!/usr/bin/env python3
"""前端浏览器全量回归（Playwright，真实 Chromium）。

覆盖本轮修的四批问题，每条断言对应一个可复现的验收点：
  A 主线不再卡死，看板「待处理→处理中」可用、提交按钮并发防重、竞态不串数据、判打回不丢稿
  B 状态与连续性，URL 可复原筛选/Tab/视图、路由返回还原滚动、面包屑与标题
  C 交互与无障碍，无原生弹窗、label 关联、对比度、日期格式化、等宽数字、空状态文案
  D 打磨，入口包已拆、focus 落到 main、skip link

用法（需先起后端 18000 与前端 5173，并跑过 scripts/ui_seed.py）：
    python3 scripts/ui_regression.py
    UI_BASE=http://127.0.0.1:18000 python3 scripts/ui_regression.py
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_browser import launch_browser  # noqa: E402
from ui_testkit import expand_password_form, logout, SCROLL_CONTAINER, scroll_top_text, suppress_onboarding, wait_leave_login, wait_scroll_top  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
# 种子文件路径可覆盖（PMTOOL_SEED_FILE）：隔离验证不能读共享那份
SEED_PATH = os.environ.get(
    "PMTOOL_SEED_FILE", os.path.join(ROOT, "backups", "ui_seed.json")
)
UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5173")
API = os.environ.get(
    "PMTOOL_API", os.environ.get("UI_BASE", "http://127.0.0.1:18000")
).rstrip("/")

failures: list[str] = []
passes = 0
ACCOUNTS: dict = {}


def ok(cond: bool, msg: str) -> None:
    global passes
    if cond:
        passes += 1
        print(f"  ✅ {msg}")
    else:
        failures.append(msg)
        print(f"  ❌ {msg}")


def api(path: str, who: str):
    """直连后端。who 是账号名：先登录换 token，再带 Authorization 调接口。

    X-User-Id 旁路已删除，只能走真实账号密码登录。
    """
    acc = ACCOUNTS[who]
    token = _login(acc["username"], acc["password"])
    req = urllib.request.Request(
        f"{API}{path}", headers={"Authorization": f"Bearer {token}"}
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def login_page(page, who: str) -> None:
    """在浏览器里用账号密码登录（真实填表 + 点登录）。

    先登出：**已登录时 /login 会自己跳回业务页**（Login.vue 的 onMounted 会
    resolveAuth 一次，拿到用户就 router.replace），直接填表会找不到输入框。
    """
    acc = ACCOUNTS[who]
    logout(page)
    # 清登录态用 init script：在**页面脚本执行前**清掉 localStorage，
    # 这样只需要一次导航。
    #
    # 原来这里是 goto(/login) → evaluate(localStorage.clear()) → 再 goto(/login)，
    # 第二次导航会打断第一次正在加载的模块图（路由组件是动态 import），
    # WebKit 下报 CORS 与「Importing a module script failed」。
    #
    # 为什么不能用 page.evaluate 清：首次调用时当前页可能是 about:blank，
    # 无 origin 的文档读 localStorage 会抛 SecurityError；
    # 而 goto 到 /login 再 evaluate 清理、然后还要再 goto 一次，
    # 又回到「连续两次导航」的老问题。
    #
    # init script 只对**后续**导航生效（注册之前的导航不受影响），
    # 所以注册后紧接着的这一次 goto(/login) 就是干净的登录页。
    page.context.add_init_script("() => { try { localStorage.clear(); } catch (e) {} }")
    page.goto(f"{UI}/login")
    page.wait_for_timeout(400)
    expand_password_form(page)
    page.locator("#login-username").fill(acc["username"])
    page.locator("#login-password").fill(acc["password"])
    page.locator("#login-password-submit").click()
    wait_leave_login(page)
    page.wait_for_timeout(700)


_tokens: dict[str, str] = {}


def _login(username: str, password: str) -> str:
    if username in _tokens:
        return _tokens[username]
    body = json.dumps({"username": username, "password": password}).encode()
    req = urllib.request.Request(
        f"{API}/api/auth/login", data=body, method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        payload = json.loads(r.read())
    _tokens[username] = payload["token"]
    return _tokens[username]


def main() -> None:
    global ACCOUNTS
    seed = json.load(open(SEED_PATH))
    ACCOUNTS = seed["accounts"]
    # 账号名（登录用）+ user id（比对 assignee_id 用）
    qa, dev, lead = "qa", "dev", "lead"
    dev_uid = seed["dev"]
    project = seed["project"]

    with sync_playwright() as p:
        b = launch_browser(p)
        page = b.new_page(viewport={"width": 1440, "height": 900})
        suppress_onboarding(page)
        # 关掉浏览器自己的滚动恢复：go_back 是 history 导航，
        # history.scrollRestoration 默认 auto，浏览器会把上次的
        # 位置恢复回来 —— 那是浏览器的行为，不是路由代码的。
        # 不关掉就跟路由的还原抢，量到的是浏览器那一手的结果（时好时坏）。
        # add_init_script 每次导航都生效，不用担心某个 goto 把设置冲掉。
        page.add_init_script("()=>{try{history.scrollRestoration='manual';}catch(e){}}")
        console_errors: list[str] = []
        page.on(
            "console",
            lambda m: console_errors.append(f"{m.type}: {m.text[:160]}")
            if m.type == "error"
            else None,
        )
        page.on("pageerror", lambda e: console_errors.append(f"pageerror: {e}"))

        # 统计 POST 次数（并发防重靠它）
        posts: list[str] = []
        page.on(
            "request",
            lambda r: posts.append(r.url.split("/api")[-1])
            if r.method == "POST" and "/api/" in r.url
            else None,
        )

        # ------------------------------------------------------------------
        print("\n== A1 看板「待处理 → 处理中」真的能走通（原来必 409） ==")
        # 确保有一张待处理卡
        rows = api(f"/api/follow-ups?project_id={project}", qa)
        pending = [r for r in rows if r["status"] == "待处理"]
        login_page(page, dev)
        page.goto(f"{UI}/board?view=board")
        page.wait_for_timeout(1600)
        # 看板列出全部项目的工单，只挑本项目、且指派给当前 dev 的卡片（否则 403）
        my_ids = {r["id"] for r in pending if r.get("assignee_id") == dev_uid}
        cards = [
            c
            for c in page.locator('.bl-col[data-col="待处理"] .bl-card').all()
            if c.get_attribute("data-fid") in my_ids
        ]
        pending_cards = cards
        ok(len(pending_cards) >= 1, f"待处理列有本项目的卡片（{len(pending_cards)} 张）")
        if pending_cards:
            card = pending_cards[0]
            fid = card.get_attribute("data-fid")
            # 看板卡片现在直出主操作按钮（不再折叠进「改状态…」下拉）
            card.locator('button:has-text("开始处理")').click()
            page.wait_for_timeout(1600)
            now = {r["id"]: r["status"] for r in api("/api/follow-ups", qa)}
            ok(now.get(fid) == "处理中", f"服务端状态已变「处理中」（实际 {now.get(fid)}）")
        else:
            ok(False, "待处理列没有本项目的卡片，无法验证开始处理")

        # ------------------------------------------------------------------
        print("\n== A2 提交按钮并发防重（同一 tick 连点只发 1 个 POST） ==")
        # 2026-12-24 角色改造后建项目归管理员（后端 create_project 先判 is_admin），
        # 产品角色看不到「建项目」按钮 —— 这里得用管理员（lead）登录。
        login_page(page, lead)
        page.goto(f"{UI}/projects")
        page.wait_for_timeout(1400)
        page.locator('button:has-text("建项目")').click()
        page.wait_for_timeout(400)
        page.locator('[role=dialog] input').first.fill("回归-并发项目")
        posts.clear()
        page.evaluate(
            """() => {
                // 弹窗提交按钮的文案随设计变过（「创建」→「建好项目」），
                // 这里按「主按钮」找，别绑死整句。
                const btns = [...document.querySelectorAll('[role="dialog"] button')];
                const btn = btns.find(b => b.textContent.includes('建好项目'))
                         || btns.find(b => b.textContent.includes('创建'));
                if (!btn) return;
                btn.click(); btn.click(); btn.click();
            }"""
        )
        page.wait_for_timeout(1500)
        created_posts = [u for u in posts if u.startswith("/projects")]
        ok(len(created_posts) == 1, f"3 次连点只发 1 个 POST（实际 {len(created_posts)}）")

        # ------------------------------------------------------------------
        print("\n== A3 筛选竞态：慢响应不覆盖新结果 ==")

        def slow_all(route):
            if "filter=all" in route.request.url:
                time.sleep(1.2)
            route.continue_()

        page.route("**/api/rounds*", slow_all)
        login_page(page, qa)
        page.goto(f"{UI}/acceptance?filter=pending")
        page.wait_for_timeout(1400)
        page.locator(".yz-segment__btn", has_text="全部轮次").click()
        page.wait_for_timeout(50)
        page.locator(".yz-segment__btn", has_text="待验收").click()
        page.wait_for_timeout(2600)
        ok("filter=pending" in page.url, f"URL 停在 pending（{page.url.split('5173')[-1]}）")
        # pending 的结果集不含非待验收 → 行数应为 0（种子里两轮已打回）
        pending_rows = api("/api/rounds?filter=pending", qa)
        ok(
            page.locator(".vxe-body--row").count() == len(pending_rows),
            f"待验收行数与接口一致（页面 {page.locator('.vxe-body--row').count()} / 接口 {len(pending_rows)}）",
        )
        page.unroute("**/api/rounds*")

        # ------------------------------------------------------------------
        print("\n== A4 判打回：内联校验 + 草稿 + Esc 确认 + 遮罩不关 ==")
        rounds = api(f"/api/projects/{project}/rounds", qa)
        pending_round = [r for r in rounds if r["result"] == "待验收"]
        if pending_round:
            # 验收轮次 Tab 已从项目详情页移除（2026-12-23 用户要求），
            # 只在 /acceptance 页了。这里走验收页的「判打回」。
            page.goto(f"{UI}/acceptance")
            page.wait_for_timeout(1800)
            page.locator('button:has-text("判打回")').first.click()
            page.wait_for_timeout(600)
            ok(page.locator('[role=dialog]').count() == 1, "判打回弹窗已打开")
            page.locator('button:has-text("打回并生成工单"), button:has-text("提交打回")').click()
            page.wait_for_timeout(400)
            ok(page.locator(".yz-field__error").count() >= 1, "空标题提交有内联报错（不是 alert）")
            ok(page.locator('[role=dialog]').count() == 1, "校验失败弹窗不关")
            # 用 id 不用 [role="dialog"] input nth(1)：D6 在标题前面加了「打回原因分类」
            # n-select（能过滤 → 内部也有 input），按序号取就填进了那个下拉框，
            # 标题没填 → 提交一直过不了校验 → 后面 5 条断言连锁失败。
            page.locator("#issue-title-0").fill("回归-问题标题")
            page.wait_for_timeout(300)
            draft = page.evaluate(
                "() => Object.keys(sessionStorage).filter(k => k.includes('reject_draft')).length"
            )
            ok(draft >= 1, "填写内容写入草稿")
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
            ok(page.locator('[role=alertdialog]').count() == 1, "Esc 有内容时弹确认（不静默丢失）")
            if page.locator('[role=alertdialog]').count():
                page.locator('[role="alertdialog"] button:has-text("继续填写")').click()
                page.wait_for_timeout(400)
            ok(
                page.locator("#issue-title-0").input_value() == "回归-问题标题",
                "继续填写后内容还在",
            )
            page.mouse.click(40, 400)
            page.wait_for_timeout(400)
            ok(page.locator('[role=dialog]').count() == 1, "点遮罩不关闭（mask-closable=false）")
            page.locator('button:has-text("打回并生成工单"), button:has-text("提交打回")').click()
            page.wait_for_timeout(2000)
            ok(page.locator('[role=dialog]').count() == 0, "提交成功关闭弹窗")
            ok(page.locator("li.yz-toast").count() >= 1, "成功有 toast 反馈")
        else:
            ok(True, "（种子没有待验收轮次，跳过弹窗流程）")

        # ------------------------------------------------------------------
        print("\n== B1 URL 可复原筛选/Tab/视图 ==")
        page.goto(f"{UI}/acceptance?filter=all")
        page.wait_for_timeout(1200)
        all_rows = api("/api/rounds?filter=all", qa)
        ok(
            page.locator(".vxe-body--row").count() == len(all_rows),
            f"filter=all 显示全部（页面 {page.locator('.vxe-body--row').count()} / 接口 {len(all_rows)}）",
        )
        page.goto(f"{UI}/projects/{project}?tab=docs")
        page.wait_for_timeout(1200)
        # 旧链接 ?tab=docs 落到「需求」Tab（需求文档已改为需求的一对一字段）
        ok(page.locator("h3:has-text('需求')").is_visible(), "?tab=docs 直接落在需求 Tab")

        # ------------------------------------------------------------------
        print("\n== B2 面包屑 + 标题 + 焦点 ==")
        page.goto(f"{UI}/projects/{project}?tab=rounds")
        page.wait_for_timeout(1800)
        # 标题是两步设的：路由 meta.title 先给「项目详情 · …」，
        # 详情页拿到项目名后再覆盖成「<项目名> · …」。
        # 断言要的是第二步的结果，所以等「不再是项目详情」：
        # 固定 sleep 不足以覆盖整套回归跑到这一步时的机器负载
        # （跟「工单表有行」同一个坑）。
        try:
            page.wait_for_function(
                "() => document.title.includes('you.zi 研发过程管理')"
                " && !document.title.includes('项目详情')",
                timeout=15000,
            )
        except Exception:
            pass
        ok(
            "· you.zi 研发过程管理" in page.title() and "项目详情" not in page.title(),
            f"标题带项目名：{page.title()}",
        )
        ok(page.locator(".pd-crumb").count() == 1, "有面包屑")
        ok(
            page.evaluate("() => document.activeElement.tagName") == "MAIN",
            "切页后焦点落在 main",
        )
        ok(page.locator("a.skip-link").count() == 1, "有跳到主内容链接")

        # ------------------------------------------------------------------
        print("\n== B3 滚动位置还原 ==")
        page.set_viewport_size({"width": 1200, "height": 320})
        page.goto(f"{UI}/projects/{project}?tab=overview")
        page.wait_for_timeout(2200)
        before = page.evaluate(
            "() => { const el = document.querySelector('%s');"
            " el.scrollTop = 240; return el.scrollTop; }" % SCROLL_CONTAINER
        )
        # 记下视口顶部看到的是哪条内容，返回后比对它。
        # 不能只比 scrollTop 数值：内容在视口上方加载会变高，浏览器为保持
        # 视口内容不动会把 scrollTop 同步抬高（实测 240 → 268，正好是内容
        # 增长的那 28px）—— 这时用户看到的仍是同一批内容，位置是对的。
        page.wait_for_timeout(300)
        top_before = scroll_top_text(page)
        page.locator('.yz-nav-item:has-text("项目")').click()
        page.wait_for_timeout(1200)
        page.go_back()
        # 还原是异步的（router.js 用 rAF 轮询到能滚到目标位置为止），
        # 这里轮询等它到位，别采样一次就下结论。
        #
        # 判据是**视口顶部的内容**，不是 scrollTop 数值：
        # router.js 现在按锚点还原（把「同一条内容」放回视口顶），
        # 内容高度变了的话像素会差几像素，但用户看到的仍是同一批内容。
        # 所以等的是「视口顶行变成 top_before」，像素只用来报信息。
        after, top_after = wait_scroll_top(page, top_before)
        ok(
            top_before is not None
            and top_before != ""
            and top_after == top_before,
            f"返回后滚动位置还原（{before} → {after}，视口顶行前={top_before!r} 后={top_after!r}）",
        )
        page.set_viewport_size({"width": 1440, "height": 900})

        # ------------------------------------------------------------------
        print("\n== C1 无原生 alert/confirm ==")
        page.goto(f"{UI}/acceptance?filter=all")
        page.wait_for_timeout(1400)
        # 点一次危险操作看是否走 n-dialog（有 pending 轮次时）。
        # 注意：A4 段已经把那轮待验收打回了，这里必须重新查一次，
        # 否则会以为还有 pending 行、去点并不存在的「判通过」而超时。
        pending_round = [r for r in api("/api/rounds?filter=pending", qa)]
        if pending_round:
            page.locator('button:has-text("判通过")').first.click()
            page.wait_for_timeout(500)
            ok(page.locator('[role=alertdialog]').count() == 1, "判通过用 n-dialog 确认（不是原生 confirm）")
            if page.locator('[role=alertdialog]').count():
                page.locator('[role="alertdialog"] button:has-text("取消")').click()
                page.wait_for_timeout(300)
        else:
            ok(True, "（无待验收轮次，跳过确认框检查）")

        # ------------------------------------------------------------------
        print("\n== C2 无障碍与排版 ==")
        page.goto(f"{UI}/projects/{project}?tab=overview")
        page.wait_for_timeout(2000)
        labels = page.evaluate(
            """() => [...document.querySelectorAll('label[for]')]
                 .map(l => ({for: l.htmlFor, found: !!document.getElementById(l.htmlFor)}))"""
        )
        ok(all(x["found"] for x in labels), f"所有 label[for] 都能命中 input（{len(labels)} 个）")
        aria = page.evaluate(
            "() => [...document.querySelectorAll('[aria-label]')].map(e => e.getAttribute('aria-label'))"
        )
        ok(len(aria) >= 3, f"下拉框有可访问名称（{aria[:6]}）")
        # .yz-note 元素不存在时 querySelector 返回 null，
        # getComputedStyle(null) 会抛 TypeError —— 那会让脚本直接崩掉，
        # 后面的断言一条都跑不到，测试形同虚设。
        # 所以取不到就返回 null，由断言自己区分「元素不存在」和「颜色不对」。
        #
        # 断言的是「.yz-note 用的是 --yz-ink-ghost 这个 token」，不是某个具体色值：
        # 做法是塞一个探针元素（color: var(--yz-ink-ghost)）读它的计算色，
        # 再与 .yz-note 的计算色比。2026-12-29 视觉重做换了整套色板，
        # 写死 rgb(101,106,109) 会把「token 换了值」误报成「note 没走 token」。
        # 要抓的错（note 硬编码了别的色、没走 token）这个断言照样抓得住。
        note_color = page.evaluate(
            """() => {
                const el = document.querySelector('.yz-note');
                if (!el) return null;
                const probe = document.createElement('span');
                probe.style.color = 'var(--yz-ink-ghost)';
                document.body.appendChild(probe);
                const want = getComputedStyle(probe).color;
                probe.remove();
                return { got: getComputedStyle(el).color, want };
            }"""
        )
        ok(
            note_color is not None and note_color["got"] == note_color["want"],
            f".yz-note 次要文字色走 --yz-ink-ghost（实际 {note_color['got'] if note_color else '页面里没有 .yz-note 元素'}"
            f"，token 是 {note_color['want'] if note_color else '—'}）",
        )
        # 操作按钮的命中区：视觉高度是画布的 28px（画布 buttons 件：
        # height 28px; min-width 48px），但**命中区**要 ≥44×44
        # （WCAG 2.5.5 / gestures 技能）。
        #
        # 两者分离的实现是伪元素撑开（.yz-action-cell .yz-btn::after，
        # width: max(100%, var(--pm-hit-min))），所以量命中区不能量
        # 按钮自身的 getBoundingClientRect —— 那是 28px。
        # 这里量按钮与其 ::after 的并集：命中区 = 两者在页面上的覆盖范围。
        hit = page.evaluate(
            """() => {
              const btns = [...document.querySelectorAll('.yz-action-cell button')].slice(0, 3);
              return btns.map(b => {
                const r = b.getBoundingClientRect();
                const cs = getComputedStyle(b, '::after');
                // ::after 是绝对定位 + translate(-50%,-50%) 居中，
                // 尺寸看 width/height；没定义内容时尺寸为 0
                const w = parseFloat(cs.width) || 0;
                const h = parseFloat(cs.height) || 0;
                const hitW = Math.max(r.width, w);
                const hitH = Math.max(r.height, h);
                return {
                  text: b.textContent.trim().slice(0, 6),
                  visual: [Math.round(r.width), Math.round(r.height)],
                  hit: [Math.round(hitW), Math.round(hitH)],
                };
              });
            }"""
        )
        ok(
            all(h["hit"][0] >= 44 and h["hit"][1] >= 44 for h in hit) if hit else True,
            f"操作按钮命中区 ≥44×44（{[h['hit'] for h in hit]}）",
        )
        # 视觉高度 = 画布的 28px（画布 buttons 件：height 28px）。
        # 命中区靠伪元素撑开，按钮本身不撑高——撑高会让行高跟着长，
        # 表格比画布高一倍。这条断言防的就是「为了让命中区达标把按钮撑高」。
        ok(
            all(h["visual"][1] == 28 for h in hit) if hit else True,
            f"按钮视觉高度按画布 28px（{[h['visual'][1] for h in hit]}）",
        )
        ok(
            page.evaluate(
                "() => [...document.styleSheets].flatMap(s => { try { return [...s.cssRules] } catch { return [] } }).some(r => (r.conditionText||'').includes('prefers-reduced-motion'))"
            ),
            "存在 prefers-reduced-motion 规则",
        )

        # ------------------------------------------------------------------
        print("\n== C3 日期格式统一 + 等宽数字 + 空状态文案 ==")
        # 验收轮次只在 /acceptance 页（项目详情页的「验收轮次」Tab 已移除）。
        page.goto(f"{UI}/acceptance?filter=all")
        page.wait_for_timeout(1600)
        txt = page.locator(".vxe-table").filter(
            has=page.locator("th", has_text="对照的需求版本")
        ).first.inner_text()
        ok("T" not in txt and "+00:00" not in txt, "提交时间已本地化（无 ISO 原始串）")
        # 断言**格式**而不是具体年份：种子里的提交时间是「跑脚本的那一刻」，
        # 写死 2026- 会在跨年之后必然红（实测 2027-01-01 那天就红了）。
        ok(
            re.search(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", txt) is not None,
            "日期形如 2026-12-18 18:36（格式，不绑年份）",
        )
        page.goto(f"{UI}/metrics")
        page.wait_for_timeout(1400)
        ok(
            page.evaluate("() => getComputedStyle(document.querySelector('.stat-value')).fontVariantNumeric").find("tabular") >= 0,
            "指标数字用 tabular-nums",
        )
        page.goto(f"{UI}/board?view=table")
        page.wait_for_timeout(1400)

        # ------------------------------------------------------------------
        print("\n== D1 入口包已拆 ==")
        dist = os.path.join(ROOT, "frontend", "dist", "assets")
        if os.path.isdir(dist):
            files = os.listdir(dist)
            entry = [f for f in files if f.startswith("index-") and f.endswith(".js")]
            vxe = [f for f in files if f.startswith("vxe-") and f.endswith(".js")]
            reka = [f for f in files if f.startswith("reka-") and f.endswith(".js")]
            ok(len(entry) == 1 and os.path.getsize(os.path.join(dist, entry[0])) < 100_000,
               f"入口 chunk < 100KB（{os.path.getsize(os.path.join(dist, entry[0]))//1024} KB）")
            ok(len(vxe) == 1 and len(reka) == 1, f"vxe / reka 独立分包（vxe={len(vxe)} reka={len(reka)}）")
        else:
            ok(False, "未找到 dist，先跑 vite build")

        # ------------------------------------------------------------------
        print("\n== 控制台零报错 ==")
        real_errors = [e for e in console_errors if "401" not in e]
        ok(len(real_errors) == 0, f"无运行时错误（{real_errors[:3]}）")

        b.close()

    print(f"\n{'='*56}\n通过 {passes} 项，失败 {len(failures)} 项")
    if failures:
        print("失败项：")
        for f in failures:
            print("  -", f)
        sys.exit(1)


if __name__ == "__main__":
    main()
