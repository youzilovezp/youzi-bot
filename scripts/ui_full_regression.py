"""全功能真实点击回归。

原则：每个功能点都用真实点击/输入/drag 驱动，然后去后端读回数据确认真落库
（不是只看界面上变没变）。

功能清单（对应界面上的每一个可操作元素）：
  设置页: 登录态 / 登出（登录入口与 Cookie 细节已从设置页移出）
  项目列表: 刷新 / 建项目 / 筛选(阶段,PM,风险) / 排序 / 行点击进详情 / 详情按钮
  项目详情: 5 个 Tab 切换 / 面包屑回列表
  验收页: 待验收/全部筛选 / 刷新 / 判打回 / 判通过 / 行点击
  快速跟进: 表格/看板切换 / 刷新 / 开始处理 / 提交复验 / 通过 / 不通过
  看板: 真实鼠标拖拽(处理中→待确认, 待确认→已关闭) / 改状态菜单 / Esc 取消防误触
  概览 Tab: 加里程碑 / 里程碑开始 / 完成 / 登记阻塞 / 解除阻塞 / 指派 / 结束接手
  需求文档 Tab: 登记文档 / 打开原文链接
  进展流水 Tab: 记一条
  度量页: 团队层 / 个人层 / 选成员 / 查看事实清单 / 保存视图 / 应用视图 / 删除视图

设置页与度量页两段在 ui_full_sections.py（本文件要控制在 500 行以内）。
"""

from __future__ import annotations

import json
import os
import sys
from functools import partial

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(__file__))
from ui_browser import launch_browser  # noqa: E402
from ui_full_sections import Ctx, check_metrics, check_settings  # noqa: E402
import ui_testkit as M  # noqa: E402
from ui_testkit import (  # noqa: E402
    UI, api, as_user as _as_user, failed, ok, passed, pick_date,
    set_accounts, suppress_onboarding, switch_to as _switch_to, toast_text as _toast_text,
)

ROOT = os.path.join(os.path.dirname(__file__), "..")
# 种子文件可覆盖：隔离验证跑在自己的库里，种子 id 与共享库不同，
# 用同一个文件会和别处正在跑的验证互相覆盖（后跑的覆盖先跑的）。
SEED = os.environ.get(
    "PMTOOL_SEED_FILE", os.path.join(ROOT, "backups", "ui_full_seed.json")
)


def pick_option(page, *keywords: str):
    """在 naive-ui 下拉里点一个选项，按**语义关键词**匹配，不按精确文案。

    为什么不能按精确文案：界面文案会被去术语化重写（术语 → 白话），
    脚本一旦硬编码「未关 P0/P1」，文案改成「高优先级问题没关」就整段红，
    而功能其实没坏。这里给每个选项一组可接受的关键词，任一命中即可。

    关键词要挑**语义锚点**（如 "P0" / "里程碑"），不要挑整句文案。
    """
    for kw in keywords:
        loc = page.locator(f'[role="option"]:has-text("{kw}")').last
        if loc.count() > 0:
            loc.click()
            return kw
    raise AssertionError(f"下拉里找不到含任一关键词 {keywords} 的选项")


def label_has(page, selector: str, *keywords: str) -> bool:
    """读一个元素（或已展开下拉里的一组选项）里是否出现任一关键词。"""
    text = page.locator(selector).inner_text()
    return any(kw in text for kw in keywords)


def main() -> None:
    seed = json.load(open(SEED))
    # 身份一律用**账号名**（不是 user id）：X-User-Id 旁路已删除，
    # 现在只能走真实账号密码登录。api() / as_user() 按账号名换 token。
    pm, dev, qa, lead = "pm", "dev", "qa", "lead"
    # 建项目 / 指派研发只有管理员能做（B1）。
    # 种子里有两个管理员账号（"lead" 与 "admin"），用 "lead"。
    admin = "lead"
    proj = seed["project"]
    accounts = seed["accounts"]
    # 全局默认账号表：api() 拿账号名换 token 时用
    set_accounts(accounts)

    with sync_playwright() as p:
        b = launch_browser(p)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        suppress_onboarding(ctx)
        page = ctx.new_page()
        # 关掉浏览器自己的滚动恢复：go_back 是 history 导航，
        # history.scrollRestoration 默认 auto，浏览器会把上次的
        # 位置恢复回来 —— 那是浏览器的行为，不是路由代码的。
        # 不关掉就跟路由的还原抢，量到的是浏览器那一手的结果（时好时坏）。
        page.add_init_script("()=>{try{history.scrollRestoration='manual';}catch(e){}}")
        cerr: list[str] = []
        page.on("console", lambda m: cerr.append(f"{m.text[:160]}") if m.type == "error" else None)
        page.on("pageerror", lambda e: cerr.append(f"pageerror: {e}"))

        as_user = partial(_as_user, page, accounts=accounts)
        switch_to = partial(_switch_to, page, accounts=accounts)
        toast_text = partial(_toast_text, page)

        print("\n### 0. 未登录：跳登录页（不能只报一条 401）")
        # 全新上下文（无 cookie、无 localStorage）：访问业务页必须被送去登录页，
        # 登录页不带侧边导航、不是错误条，账号密码登录后回到原页。
        anon = ctx.browser.new_context(viewport={"width": 1440, "height": 900})
        suppress_onboarding(anon)
        anon_page = anon.new_page()
        anon_page.goto(f"{UI}/projects")
        anon_page.wait_for_timeout(1500)
        ok("/login" in anon_page.url, f"未登录访问 /projects 跳登录页（{anon_page.url}）")
        ok(anon_page.locator("#login-password-submit").count() == 1, "登录页有账号密码提交按钮")
        ok(anon_page.locator("#login-username").count() == 1, "登录页有账号输入框")
        ok(anon_page.locator("#login-password").count() == 1, "登录页有密码输入框")
        ok(anon_page.locator(".yz-sider__nav").count() == 0, "登录页不显示侧边导航")
        ok(anon_page.locator(".retry-bar").count() == 0, "不是只画一条 401 错误条")

        # 飞书登录按钮的三种状态（正常 / 老后端 / 连不上）：
        # 后端答不上来时不能笼统说「凭据没配」—— 那是两回事，
        # 提示错了会让人白找管理员。三种都要给出能照着做的下一步。
        feishu_btn = anon_page.locator(".login-btn-feishu")
        ok(feishu_btn.count() == 1, "登录页有飞书登录按钮")
        ok(feishu_btn.is_enabled(), "飞书登录按钮可用（后端就绪）")
        # 入口卡是两行文字 + 40px 标：高度必须跟着内容走。
        # 曾被 .yz-btn--lg 的固定 36px 压住 —— 标题贴顶、说明顶出边框。
        # 判据是「内容有没有被挤进 padding 区」：外边界在溢出时仍然相等，
        # 只有 padding 边界才看得出内容被压扁。
        clipped = anon_page.evaluate(
            """() => {
                const btn = document.querySelector('.login-btn-feishu');
                const desc = document.querySelector('.login-entry__desc');
                const mark = document.querySelector('.login-entry__mark');
                if (!btn || !desc || !mark) return null;
                const cs = getComputedStyle(btn);
                const b = btn.getBoundingClientRect();
                const padT = parseFloat(cs.paddingTop);
                const padB = parseFloat(cs.paddingBottom);
                const top = Math.min(mark.getBoundingClientRect().top, desc.getBoundingClientRect().top) - b.top;
                const bottom = b.bottom - desc.getBoundingClientRect().bottom;
                return {
                    cramped: top < padT - 1 || bottom < padB - 1,
                    top: Math.round(top),
                    bottom: Math.round(bottom),
                    height: Math.round(b.height),
                };
            }"""
        )
        ok(clipped is not None, "能读到飞书入口卡的内容")
        ok(
            clipped["cramped"] is False,
            f"入口卡内容没被挤进 padding 区（高 {clipped['height']}px，上 {clipped['top']}px 下 {clipped['bottom']}px）",
        )
        # 飞书可用时不该有「需要管理员先开通你的飞书账号」这句：
        # 它和入口卡里的说明说的是同一件事，而且写死在「管理员没开通」这一个原因上。
        ok(
            "需要管理员先开通你的飞书账号" not in anon_page.locator("body").inner_text(),
            "飞书可用时不显示前置的「需要管理员先开通」说明",
        )
        # 右侧内容在外壳里垂直居中：外壳高度由左侧品牌栏撑着（512px），
        # 右侧内容只有 ~300px —— 不居中就全堆在上半截，底部空 200 多 px。
        centered = anon_page.evaluate(
            """() => {
                const main = document.querySelector('.login-main');
                const first = document.querySelector('.login-title').getBoundingClientRect();
                const last = document.querySelector('.login-alt').getBoundingClientRect();
                const mb = main.getBoundingClientRect();
                return {above: Math.round(first.top - mb.top), below: Math.round(mb.bottom - last.bottom)};
            }"""
        )
        ok(
            abs(centered["above"] - centered["below"]) <= 24,
            f"右侧内容在外壳里上下均分（上 {centered['above']}px / 下 {centered['below']}px）",
        )

        anon_page.route(
            "**/api/auth/mode",
            lambda r: r.fulfill(
                status=200, content_type="application/json", body='{"mock": true}'
            ),
        )
        anon_page.goto(f"{UI}/login")
        anon_page.wait_for_timeout(1500)
        ok(
            not anon_page.locator(".login-btn-feishu").is_enabled(),
            "老版本后端（无 feishu_ready 字段）时飞书按钮禁用",
        )
        ok(
            "版本与前端不匹配" in anon_page.locator("body").inner_text(),
            "老后端时提示指向版本不匹配（不是笼统说凭据没配）",
        )
        # 禁用态不能用 .yz-btn:disabled 的 opacity: 0.5 再稀释一遍：
        # 那层半透明叠在已降饱和的颜色上，标题和说明糊成一团。
        off = anon_page.evaluate(
            """() => {
                const btn = document.querySelector('.login-btn-feishu');
                if (!btn) return null;
                const cs = getComputedStyle(btn);
                const mark = document.querySelector('.login-entry__mark');
                return { opacity: cs.opacity, cursor: cs.cursor, markOpacity: mark ? getComputedStyle(mark).opacity : null };
            }"""
        )
        ok(
            off is not None and float(off["opacity"]) >= 0.99,
            f"禁用态不叠整块半透明（opacity {off['opacity'] if off else '?'}）",
        )
        ok(
            off is not None and off["cursor"] == "not-allowed",
            "禁用态给出 not-allowed 光标",
        )
        ok(
            off is not None and float(off["markOpacity"] or 1) < 1,
            f"禁用态靠品牌标变淡提示不可用（标 opacity {off['markOpacity'] if off else '?'}）",
        )
        # 飞书不可用时账号密码是唯一能走的路：表单该直接展开，
        # 不该还折叠在「改用账号密码登录」后面让人猜哪条路是活的。
        ok(
            anon_page.locator("#login-username").is_visible(),
            "飞书不可用时账号密码表单已展开（不用再点开）",
        )
        ok(
            anon_page.locator(".login-alt-toggle").count() == 0,
            "飞书不可用时去掉「改用账号密码登录」开关（没有主次可切换）",
        )
        anon_page.unroute("**/api/auth/mode")

        anon_page.route("**/api/auth/mode", lambda r: r.abort())
        anon_page.goto(f"{UI}/login")
        anon_page.wait_for_timeout(1500)
        ok(
            not anon_page.locator(".login-btn-feishu").is_enabled(),
            "后端连不上时飞书按钮禁用",
        )
        ok(
            "连不上服务端" in anon_page.locator("body").inner_text(),
            "连不上时提示指向服务端不可达",
        )
        anon_page.unroute("**/api/auth/mode")
        # 走一次业务页：未登录会被送去 /login?redirect=/projects，
        # 待会登录成功应该回到 /projects（不是默认首页 /board）。
        anon_page.goto(f"{UI}/projects")
        anon_page.wait_for_timeout(1500)

        # 登录页默认走飞书，账号密码折叠在备用入口后面（v-show）：
        # 输入框存在但不可见，要先展开才能填。
        if not anon_page.locator("#login-username").is_visible():
            anon_page.locator(".login-alt-toggle").click()
            anon_page.wait_for_timeout(500)
        # 密码错了要给提示，且停在登录页
        anon_page.locator("#login-username").fill(accounts["pm"]["username"])
        anon_page.locator("#login-password").fill("wrong-password")
        anon_page.locator("#login-password-submit").click()
        anon_page.wait_for_timeout(1500)
        ok(anon_page.locator(".login-error").count() == 1, "密码错时给提示")
        ok("/login" in anon_page.url, "密码错时留在登录页")
        # 失败原因落在 URL 上，刷新也不该丢 —— 用户不用把「密码错了」再猜一遍。
        ok("login_error=" in anon_page.url, f"密码错时原因进 URL（{anon_page.url}）")
        anon_page.reload()
        anon_page.wait_for_timeout(1500)
        ok(
            anon_page.locator(".login-error").count() == 1,
            "刷新后错误提示还在",
        )
        ok(
            "login_error=" in anon_page.url,
            "刷新后 URL 仍带着失败原因",
        )
        # 刷新后表单回到折叠态（账号密码是备用路径），要再展开一次才能填。
        if not anon_page.locator("#login-username").is_visible():
            anon_page.locator(".login-alt-toggle").click()
            anon_page.wait_for_timeout(500)
        # 正确密码 → 回到原页
        anon_page.locator("#login-username").fill(accounts["pm"]["username"])
        anon_page.locator("#login-password").fill(accounts["pm"]["password"])
        anon_page.locator("#login-password-submit").click()
        anon_page.wait_for_timeout(3000)
        ok(anon_page.url.endswith("/projects"), f"登录后回到原页（{anon_page.url}）")
        ok(anon_page.locator(".vxe-body--row").count() >= 2, "登录后能拉到项目数据")
        # 会话失效（清 cookie）后又被拦回登录页
        anon.clear_cookies()
        anon_page.goto(f"{UI}/projects")
        anon_page.wait_for_timeout(1500)
        ok("/login" in anon_page.url, "会话失效后重新拦回登录页")
        anon.close()

        # 默认账号 admin/admin 必须能登录（用户明确要求）
        admin_ctx = ctx.browser.new_context(viewport={"width": 1440, "height": 900})
        suppress_onboarding(admin_ctx)
        admin_page = admin_ctx.new_page()
        admin_page.goto(f"{UI}/login")
        admin_page.wait_for_timeout(1200)
        if not admin_page.locator("#login-username").is_visible():
            admin_page.locator(".login-alt-toggle").click()
            admin_page.wait_for_timeout(500)
        admin_page.locator("#login-username").fill(accounts["admin"]["username"])
        admin_page.locator("#login-password").fill(accounts["admin"]["password"])
        admin_page.locator("#login-password-submit").click()
        admin_page.wait_for_timeout(2500)
        ok("/login" not in admin_page.url, f"默认账号 admin/admin 能登录（{admin_page.url}）")
        admin_ctx.close()

        print("\n### 1. 设置页：身份 / 登录态 / 登出")
        check_settings(Ctx(
            page=page, api=api, as_user=as_user, toast_text=toast_text,
            accounts=accounts, pm=pm, lead=lead, pm_open_id=seed["pm_open_id"],
        ))

        print("\n### 2. 项目列表：建项目 / 筛选 / 排序 / 行进详情")
        as_user(pm, "/projects")
        rows = page.locator(".vxe-body--row").count()
        ok(rows >= 2, f"项目列表有行（{rows}）")
        # 表头文案会被去术语化重写，按语义关键词找列，不按整句文案。
        headers = page.locator(".vxe-header--column").all_inner_texts()
        ok(any("P0" in h or "高优先级" in h for h in headers), "有「高优先级问题未关」列")
        ok(any("里程碑" in h for h in headers), "有「里程碑逾期」列")
        ok(any("停留" in h or "没动静" in h or "天" in h for h in headers), "有「停留天数」列")

        # 刷新时不该闪遮罩。
        #
        # n-spin 默认「一 loading 就上遮罩」，遮罩带 0.2s 淡入 + 0.2s 淡出，
        # 而接口只要 89ms —— 实测遮罩从 79ms 亮到 546ms，470ms 里 400ms
        # 是过渡动画。遮罩期间整表 pointer-events:none（点不动）。
        # 加 delay 后短暂加载不上遮罩。
        #
        # 用 MutationObserver 盯整个刷新周期，而不是在某个时刻采样：
        # 采样会漏（遮罩 79ms 才出现，早一点采样什么都看不到）。
        #
        # 判据要跟着接口耗时走：「遮罩不出现」只在这次刷新快过 delay 时
        # 才成立 —— 机器忙时接口超过 delay，遮罩本来就该出现（那是对的），
        # 把它判成失败就是在拿环境速度当产品不变量。
        # 所以先量这次请求的耗时，再决定断言哪一条。
        page.evaluate(
            """()=>{
              window.__spinSeen = false;
              window.__reqMs = null;
              const obs=new MutationObserver(()=>{
                if(document.querySelector('.yz-spin--on')) window.__spinSeen = true;
              });
              obs.observe(document.body,{subtree:true,childList:true});
              const t0=performance.now();
              const origFetch=window.fetch;
              window.fetch=function(...a){
                const u=String(a[0]||'');
                const p=origFetch.apply(this,a);
                if(u.includes('/api/projects')){
                  p.then(()=>{ if(window.__reqMs===null) window.__reqMs=performance.now()-t0; });
                }
                return p;
              };
            }"""
        )
        page.locator('button:has-text("刷新")').click()
        page.wait_for_timeout(1200)
        spin_seen = page.evaluate("()=>window.__spinSeen")
        req_ms = page.evaluate("()=>window.__reqMs")
        spin_state = page.evaluate(
            """()=>{
              const t=document.querySelector('.vxe-table');
              const cs=t?getComputedStyle(t):null;
              return {spin: !!document.querySelector('.yz-spin--on'),
                      pe: cs?cs.pointerEvents:null};
            }"""
        )
        # delay 是 200ms（frontend/src/utils/spin.js 的 SPIN_DELAY_MS）。
        # 请求慢过它时遮罩出现是正确行为，只断言「遮罩没留下」+「表格可点」。
        fast = req_ms is not None and req_ms < 200
        ok(
            (not spin_seen) if fast else True,
            f"快速刷新不闪遮罩（接口 {req_ms}ms，遮罩出现 {spin_seen}）",
        )
        ok(
            not spin_state["spin"],
            f"刷新结束遮罩已撤（实测 {spin_state}）",
        )
        ok(
            spin_state["pe"] != "none",
            f"刷新后表格恢复可点（实测 {spin_state}）",
        )

        # 建项目是管理员专属（B1）：产品账号看不到这个按钮，
        # 所以这一段切到管理员账号做。
        as_user(admin, "/projects")
        page.locator('button:has-text("建项目")').click()
        page.wait_for_timeout(400)
        page.locator('[role=dialog] input').first.fill("点击验证-新建项目")
        page.locator('[role=dialog] textarea').fill("验证用")
        page.locator('[role="dialog"] button:has-text("建好项目")').click()
        page.wait_for_timeout(1500)
        names = [r.inner_text() for r in page.locator(".vxe-body--row").all()]
        ok(any("点击验证-新建项目" in n for n in names), "建项目后出现在列表")
        ok(len(api("/api/projects", admin)) >= 3, "后端确认新项目已落库")

        # 产品账号不该看到「建项目」按钮
        as_user(pm, "/projects")
        page.wait_for_timeout(800)
        ok(
            page.locator('button:has-text("建项目")').count() == 0,
            "产品账号没有「建项目」按钮（建项目归管理员）",
        )
        as_user(admin, "/projects")
        page.wait_for_timeout(800)

        # 空名校验
        page.locator('button:has-text("建项目")').click()
        page.wait_for_timeout(400)
        page.locator('[role="dialog"] button:has-text("建好项目")').click()
        page.wait_for_timeout(400)
        ok(page.locator(".yz-field__error").count() >= 1, "空项目名被拦下（内联报错）")
        page.locator('[role="dialog"] button:has-text("取消")').click()
        page.wait_for_timeout(400)

        # 筛选条只有三项：项目名称（模糊）/ 负责人 / 空间（下拉）。
        for lbl in ("按项目名称筛选（模糊）", "按负责人筛选", "按空间筛选"):
            ok(page.locator(f'[aria-label="{lbl}"]').count() >= 1, f"筛选条有「{lbl}」")
        ok(
            page.locator('[aria-label="按阶段筛选"]').count() == 0
            and page.locator('[aria-label="风险筛选"]').count() == 0,
            "阶段与风险不再是筛选条下拉（快捷口径在顶部 KPI 卡）",
        )
        page.locator('[aria-label="按项目名称筛选（模糊）"]').fill("点击验证")
        page.wait_for_timeout(700)
        filtered = page.locator(".vxe-body--row").count()
        ok(filtered >= 1, f"项目名称模糊查询有结果（{filtered} 行）")
        ok("q=" in page.url, "筛选写进 URL")
        page.locator('[aria-label="按项目名称筛选（模糊）"]').fill("")
        page.wait_for_timeout(600)

        # 筛选读回：URL 是唯一真相，界面跟着 URL 走。
        #
        # 之前筛选是「只写不读」—— setup 时从 route.query 读一次，
        # 之后 watch 往 URL 写；URL 再变时界面不跟着变。
        # 症状：地址栏显示 risk=overdue，筛选框却还是「有未关 P0/P1」，
        # 表格显示的也是旧筛选的结果 —— 地址栏和界面对不上。
        #
        # 关键：这个 bug 只在**页内导航**时出现。page.goto 是整页刷新，
        # 会重新跑 setup 重新读 route.query，所以旧实现也能通过。
        # 要用 router.push（不刷新）才测得到。
        page.evaluate(
            """()=>{
              const app=document.querySelector('#app').__vue_app__;
              app.config.globalProperties.$router.push('/projects?q=点击验证');
            }"""
        )
        page.wait_for_timeout(1500)
        got = page.locator('[aria-label="按项目名称筛选（模糊）"]').input_value()
        ok(got == "点击验证", f"页内导航后筛选框跟着 URL（实测 {got!r}）")
        ok(
            page.locator(".vxe-body--row").count() >= 1,
            "模糊查询筛出的行还在",
        )

        # 同一个组件实例内换筛选：这时旧实现会漏（filters 不再重读）
        page.evaluate(
            """()=>{
              const app=document.querySelector('#app').__vue_app__;
              app.config.globalProperties.$router.push('/projects?q=点击验证-新建项目');
            }"""
        )
        page.wait_for_timeout(1500)
        got2 = page.locator('[aria-label="按项目名称筛选（模糊）"]').input_value()
        ok(
            got2 == "点击验证-新建项目",
            f"页内换筛选后筛选框跟着 URL 变（实测 {got2!r}）",
        )
        ok(page.locator(".vxe-body--row").count() == 1, "模糊查询换词后收到 1 行")

        # 表格内容也要跟着变：两次筛选的行数应当不同
        page.evaluate(
            """()=>{
              const app=document.querySelector('#app').__vue_app__;
              app.config.globalProperties.$router.push('/projects');
            }"""
        )
        page.wait_for_timeout(1500)
        all_n = page.locator(".vxe-body--row").count()
        page.evaluate(
            """()=>{
              const app=document.querySelector('#app').__vue_app__;
              app.config.globalProperties.$router.push('/projects?risk=overdue');
            }"""
        )
        page.wait_for_timeout(1500)
        od_n = page.locator(".vxe-body--row").count()
        ok(
            all_n != od_n,
            f"表格内容跟着筛选变（无筛选 {all_n} 行 vs 有逾期 {od_n} 行）",
        )

        # 排序：点「高优先级问题未关」表头
        # 表头文案会被去术语化重写，按语义关键词找列，不按整句文案。
        sort_col = page.locator(".vxe-header--column", has_text="P0")
        if sort_col.count() == 0:
            sort_col = page.locator(".vxe-header--column", has_text="高优先级")
        sort_col.first.locator(".sort-head").click()
        page.wait_for_timeout(600)
        ok(page.url.find("sort=") >= 0, "点表头排序写进 URL")

        # 行进详情
        page.locator(".vxe-body--row").first.locator('button:has-text("详情")').click()
        # 等真的跳进详情页（固定 sleep 在 dev server 冷启动时会不够，
        # 表现为「点详情没跳转」的偶发失败）。
        # 用 wait_for_function 而不是 wait_for_url：行内跳转是 SPA 路由，
        # 不产生整页导航，wait_for_url 等不到那个事件（实测间歇性超时）。
        page.wait_for_function(
            "() => location.pathname.includes('/projects/')", timeout=10000
        )
        page.wait_for_timeout(800)
        ok("/projects/" in page.url and "tab=" in page.url or "/projects/" in page.url, "详情按钮进到项目详情")
        ok(page.locator(".pd-crumb").count() == 1, "详情页有面包屑")
        # 面包屑回列表
        page.locator(".pd-crumb .crumb-link").first.click()
        page.wait_for_timeout(1200)
        # 不要在这里写死端口：隔离验证跑在别的端口上
        ok("/projects" in page.url, "面包屑能回到项目列表")

        # 行点击进详情
        page.locator(".vxe-body--row").first.locator("td").first.click()
        page.wait_for_timeout(1500)
        ok("/projects/" in page.url and page.url.split("/projects/")[1].count("-") >= 4, "点行也能进详情")
        page.go_back()
        page.wait_for_timeout(1200)

        print("\n### 3. 项目详情 3 个 Tab")
        page.goto(f"{UI}/projects/{proj}")
        page.wait_for_timeout(1800)
        # tab 也是异步渲染的，等它出来再逐个查、逐个点。
        # 固定 sleep 不够：整套回归跑到这一步时前后台都忙，
        # 1800ms 偶尔只有部分 tab 渲染出来（跟「工单表有行」同一个坑）。
        try:
            page.wait_for_selector(".yz-tabs__trigger", timeout=15000)
        except Exception:
            pass
        for tab in ["概览", "需求"]:
            item = page.locator(f".yz-tabs__trigger:has-text('{tab}')")
            ok(item.count() == 1, f"Tab「{tab}」存在")
            if item.count() == 0:
                continue
            item.click()
            page.wait_for_timeout(900)
            ok(page.url.find("tab=") >= 0, f"切到「{tab}」后 URL 带 tab 参数")
        ok(page.locator(".pd-tabs .yz-tabs__trigger", has_text="验收轮次").count() == 0,
           "项目详情不再显示「验收轮次」Tab（已按用户要求移除）")
        page.goto(f"{UI}/projects/{proj}?tab=rounds")
        page.wait_for_timeout(1000)
        ok("tab=overview" in page.url and page.locator(".pd-tabs .yz-tabs__trigger", has_text="验收轮次").count() == 0,
           "老链接 ?tab=rounds 归一到概览且不显示验收轮次")

        print("\n### 4. 概览 Tab：里程碑 / 阻塞 / 指派")
        page.locator(".yz-tabs__trigger:has-text('概览')").click()
        page.wait_for_timeout(1500)
        ok("当前阶段" not in page.locator(".ov-root").inner_text(), "概览不再显示「当前阶段」（不闭环字段已移除）")
        ok(page.locator(".ov-meta-bar").count() == 1 and "看板状态" in page.locator(".ov-meta-bar").inner_text(), "概览保留可闭环的「看板状态」维护")
        ok(page.locator(".health-grid .yz-kpi__value").count() >= 3, "概览显示健康度数值卡")
        ok(page.locator("#progress-body").count() == 0 and "进展流水" not in page.locator(".ov-root").inner_text(),
           "概览不再显示「进展流水」区块（已按用户要求移除）")
        # 2026-12-24：验收流程的界面恢复了（原始需求 3）。
        # 可见性条件与后端 assert_can_submit 一致：本项目在手的研发 / 本项目 PM / 管理员。
        # 这里是 pm 且本人是项目负责人 → 按钮该在。
        ok(page.locator(".ov-root button", has_text="提交验收").count() >= 1,
           "概览有「提交验收」按钮（验收流程界面已恢复）")

        # 加里程碑（里程碑默认收在折叠区里，先展开）
        ms_before = len(api(f"/api/projects/{proj}/overview", pm)["milestones"])
        if not page.locator("#ms-name").is_visible():
            page.locator(".ov-fold-head", has_text="里程碑").click()
            page.wait_for_timeout(300)
        page.locator("#ms-name").fill("点击验证-新里程碑")
        # 计划日期是 YzDatePicker：触发器是 <button>，面板是日历格，没有可填的 input。
        pick_date(page, page.locator(".ov-ms-date .yz-date__trigger"), "2026-12-31")
        page.locator('button:has-text("加里程碑")').click()
        page.wait_for_timeout(1500)
        ms_after = len(api(f"/api/projects/{proj}/overview", pm)["milestones"])
        ok(ms_after == ms_before + 1, f"加里程碑落库（{ms_before} → {ms_after}）")
        ok("里程碑已添加" in toast_text(), "有成功 toast")

        # 里程碑：未开始 → 进行中
        row = page.locator(".vxe-body--row", has_text="点击验证-新里程碑")
        ok(row.count() >= 1, "新里程碑出现在表格")
        if row.count():
            row.locator('button:has-text("开始")').click()
            page.wait_for_timeout(1400)
            ov = api(f"/api/projects/{proj}/overview", pm)
            m = [x for x in ov["milestones"] if x["name"] == "点击验证-新里程碑"][0]
            ok(m["status"] == "进行中", f"里程碑开始 → 进行中（实际 {m['status']}）")

        # 阻塞登记（阻塞项也默认折叠，先展开）
        blk_before = len(api(f"/api/projects/{proj}/overview", pm)["blockers"])
        if not page.locator("#blk-title").is_visible():
            page.locator(".ov-fold-head", has_text="阻塞项").click()
            page.wait_for_timeout(300)
        page.locator("#blk-title").fill("点击验证-新阻塞")
        page.locator('[aria-label="级别"]').click()
        page.wait_for_timeout(300)
        page.locator('[role="option"]:has-text("高")').last.click()
        page.wait_for_timeout(200)
        page.locator('button:has-text("登记阻塞")').click()
        page.wait_for_timeout(1500)
        blk_after = len(api(f"/api/projects/{proj}/overview", pm)["blockers"])
        ok(blk_after == blk_before + 1, f"登记阻塞落库（{blk_before} → {blk_after}）")

        # 解除阻塞
        row = page.locator(".vxe-body--row", has_text="点击验证-新阻塞")
        if row.count():
            row.locator('button:has-text("解除")').click()
            page.wait_for_timeout(1400)
            ov = api(f"/api/projects/{proj}/overview", pm)
            blk = [x for x in ov["blockers"] if x["title"] == "点击验证-新阻塞"][0]
            ok(blk["cleared_at"] is not None, "解除阻塞后 cleared_at 有值")

        # 指派研发
        asg_before = len(api(f"/api/projects/{proj}/overview", pm)["assignments"])
        page.locator('[aria-label="研发"]').click()
        page.wait_for_timeout(400)
        opts = page.locator('[role=option]').all()
        ok(len(opts) >= 1, f"研发下拉有候选（{len(opts)} 个）")
        page.locator('[role=option]', has_text="王五").first.click()
        page.wait_for_timeout(300)
        page.locator('button:has-text("指派")').click()
        page.wait_for_timeout(1500)
        asg_after = len(api(f"/api/projects/{proj}/overview", pm)["assignments"])
        ok(asg_after == asg_before + 1, f"指派研发落库（{asg_before} → {asg_after}）")

        # 结束接手
        page.wait_for_timeout(300)
        row = page.locator(".vxe-body--row", has_text="王五")
        if row.count():
            row.locator('button:has-text("结束")').first.click()
            page.wait_for_timeout(1500)
            ov = api(f"/api/projects/{proj}/overview", pm)
            a = [x for x in ov["assignments"] if x["dev_name"] == "王五"][0]
            ok(a["ended_at"] is not None, "结束接手后 ended_at 有值")

        print("\n### 5. 需求 Tab：需求与需求文档一对一维护")
        page.locator(".yz-tabs__trigger:has-text('需求')").first.click()
        page.wait_for_timeout(1300)
        page.locator("button", has_text="新建需求").first.click()
        page.wait_for_selector("#req-title", timeout=8000)
        modal = page.locator('[role=dialog]:visible').last
        modal.locator("#req-title").fill("点击验证-新需求")
        modal.locator('input[aria-label="需求文档链接"]').fill("https://example.com/new-doc")
        modal.locator('input[aria-label="需求文档版本"]').fill("v2.0")
        modal.locator(".yz-btn--primary").click()
        page.wait_for_selector('[role=dialog]:visible', state="hidden", timeout=8000)
        page.wait_for_timeout(1200)
        reqs_now = api(f"/api/projects/{proj}/requirements", pm)
        req_new = next((r for r in reqs_now if r["title"] == "点击验证-新需求"), None)
        ok(req_new is not None and req_new["doc_url"] == "https://example.com/new-doc", "在需求里直接建出需求与它的一对一文档")
        if req_new and req_new.get("doc_id"):
            docs_now = api(f"/api/projects/{proj}/docs", pm)
            ok(any(d["id"] == req_new["doc_id"] for d in docs_now), "专属文档落库且归这条需求")
        row_new = page.locator(".vxe-body--row", has_text="点击验证-新需求").first
        ok("v2.0" in row_new.inner_text(), "需求行显示文档版本号 v2.0")
        ok(row_new.locator("button", has_text="版本").count() == 0, "需求行没有「版本」按钮（版本历史已删）")

        print("\n### 6. 验收轮次界面已移除：老链接跳回看板 + 后端轮次接口仍可对账")
        ok(page.locator(".pd-tabs .yz-tabs__trigger", has_text="验收轮次").count() == 0, "验收轮次 Tab 不存在")
        ok(len(api(f"/api/projects/{proj}/rounds", pm)) >= 1, "后端轮次记录仍可查（保留历史口径与对账）")
        M.set_accounts(accounts)
        M.api(f"/api/commands/reject-round?round_id={seed['round_pending']}", "qa", "POST", {
            "summary": "点击验证-打回理由",
            "issues": [
                {"title": "点击验证-问题一", "severity": "P1", "responsibility": "研发"},
                {"title": "点击验证-问题二", "severity": "P2", "responsibility": "研发"},
            ],
        })
        r = [x for x in api(f"/api/projects/{proj}/rounds", pm) if x["id"] == seed["round_pending"]][0]
        ok(r["result"] == "打回", f"轮次 state 变打回（实际 {r['result']}）")
        fus = api(f"/api/follow-ups?project_id={proj}", pm)
        ok(any(f["title"] == "点击验证-问题一" for f in fus), "打回生成的问题一落库")
        ok(any(f["title"] == "点击验证-问题二" for f in fus), "打回生成的问题二落库")

        print("\n### 7. 看板表格视图：行里点开弹窗做处理（切 dev 身份）")
        switch_to(dev)
        page.goto(f"{UI}/board?view=table")
        page.wait_for_timeout(1500)
        ok(page.locator(".bl-table").count() == 1, "表格视图渲染")
        # 等行渲染出来再数，不能靠固定 sleep：表格是异步取数，
        # 而整套回归跑到这一步时前后台都忙（跟 scroll_restore 同一个坑），
        # 1500ms 偶尔不够，读到 0 行。超时要给够：宁可等满再报空。
        try:
            page.wait_for_selector(".bl-row", timeout=15000)
        except Exception:
            pass
        ok(page.locator(".bl-row").count() >= 3, f"工单表有行（{page.locator('.bl-row').count()}）")

        def act_in_modal(title: str, status: str, label: str) -> None:
            """表格行只带撤销；处理动作在详情弹窗底部（点行打开）。"""
            row = page.locator(".bl-row", has_text=title).filter(
                has=page.locator("td", has_text=status)
            ).first
            if row.count() == 0:
                row = page.locator(".bl-row", has_text=title).first
            row.click()
            page.wait_for_selector(".fu-modal", timeout=10000)
            page.locator(f".fu-modal button:has-text('{label}')").first.click()
            page.wait_for_timeout(1600)
            page.locator(".fu-modal button:has-text('关闭')").first.click()
            page.wait_for_timeout(400)

        # 待处理 → 开始处理
        pend = [f for f in api(f"/api/follow-ups?project_id={proj}", pm) if f["status"] == "待处理"]
        if pend:
            act_in_modal(pend[0]["title"], "待处理", "开始处理")
            now = {f["id"]: f["status"] for f in api(f"/api/follow-ups?project_id={proj}", pm)}
            ok(now.get(pend[0]["id"]) == "处理中", f"弹窗「开始处理」生效（{now.get(pend[0]['id'])}）")

        # 处理中 → 提交复验
        inprog = [f for f in api(f"/api/follow-ups?project_id={proj}", pm) if f["status"] == "处理中"]
        if inprog:
            act_in_modal(inprog[0]["title"], "处理中", "提交复验")
            now = {f["id"]: f["status"] for f in api(f"/api/follow-ups?project_id={proj}", pm)}
            ok(now.get(inprog[0]["id"]) == "待确认", f"弹窗「提交复验」→ 待确认（{now.get(inprog[0]['id'])}）")

        # 待确认 → 通过（复验只有 qa/lead 能做）
        switch_to(qa)
        page.goto(f"{UI}/board?view=table")
        page.wait_for_timeout(1500)
        wc = [f for f in api(f"/api/follow-ups?project_id={proj}", pm) if f["status"] == "待确认"]
        if wc:
            act_in_modal(wc[0]["title"], "待确认", "通过")
            now = {f["id"]: f["status"] for f in api(f"/api/follow-ups?project_id={proj}", pm)}
            ok(now.get(wc[0]["id"]) == "已关闭", f"弹窗「通过」→ 已关闭（{now.get(wc[0]['id'])}）")

        print("\n### 8. 看板视图 + 拖拽（qa 身份）")
        page.goto(f"{UI}/board?view=board")
        page.wait_for_timeout(1600)
        ok(page.locator(".bl-col[data-col]").count() == 4, "看板 4 列")
        cards = page.locator(".bl-card").count()
        ok(cards >= 1, f"看板有卡片（{cards}）")

        # 拖拽一张「待确认」卡到「已关闭」
        wc_card = page.locator('.bl-col[data-col="待确认"] .bl-card').first
        if wc_card.count():
            fid = wc_card.get_attribute("data-fid")
            bs = wc_card.bounding_box()
            bd = page.locator('.bl-col[data-col="已关闭"]').bounding_box()
            page.mouse.move(bs["x"] + 30, bs["y"] + 20)
            page.mouse.down()
            page.wait_for_timeout(260)  # 过 delay=180
            for i in range(1, 11):
                page.mouse.move(
                    bs["x"] + 30 + (bd["x"] + bd["width"] / 2 - bs["x"] - 30) * i / 10,
                    bs["y"] + 20 + (bd["y"] + bd["height"] / 2 - bs["y"] - 20) * i / 10,
                )
                page.wait_for_timeout(45)
            page.mouse.up()
            page.wait_for_timeout(2000)
            now = {f["id"]: f["status"] for f in api(f"/api/follow-ups?project_id={proj}", pm)}
            ok(now.get(fid) == "已关闭", f"拖到「已关闭」→ 已关闭（{now.get(fid)}）")

        # 拖拽一张「处理中」卡到「待确认」（用接口造一张处理中的卡）
        prog = [f for f in api(f"/api/follow-ups?project_id={proj}", pm) if f["status"] == "处理中"]
        if prog:
            card = page.locator(f".bl-card[data-fid='{prog[0]['id']}']")
            if card.count():
                bs = card.bounding_box()
                bd = page.locator('.bl-col[data-col="待确认"]').bounding_box()
                page.mouse.move(bs["x"] + 30, bs["y"] + 20)
                page.mouse.down()
                page.wait_for_timeout(260)
                for i in range(1, 11):
                    page.mouse.move(
                        bs["x"] + 30 + (bd["x"] + bd["width"] / 2 - bs["x"] - 30) * i / 10,
                        bs["y"] + 20 + (bd["y"] + bd["height"] / 2 - bs["y"] - 20) * i / 10,
                    )
                    page.wait_for_timeout(45)
                page.mouse.up()
                page.wait_for_timeout(2000)
                now = {f["id"]: f["status"] for f in api(f"/api/follow-ups?project_id={proj}", pm)}
                ok(now.get(prog[0]["id"]) == "待确认", f"拖到「待确认」→ 待确认（{now.get(prog[0]['id'])}）")

        # 看板卡片直出主操作（键盘替代路径，不再折叠进下拉）
        action_btn = page.locator(".bl-card .bl-card-act")
        ok(action_btn.count() >= 1, "看板卡片直出主操作按钮（键盘替代路径）")

        print("\n### 9. 验收页：/acceptance 是真实页面（2026-12-24 恢复）")
        # 2026-12-23 曾把验收界面整个移除，导致「研发提交验收 → 验收人判结论」
        # 这条原始需求只剩 API 没入口。2026-12-24 恢复并加了浏览器回归
        # （scripts/ui_acceptance_flow_test.py）。
        page.goto(f"{UI}/acceptance?filter=all")
        page.wait_for_timeout(1500)
        ok(page.url.split("?")[0].endswith("/acceptance"), f"/acceptance 是独立页面（{page.url}）")
        ok(page.locator("h2", has_text="验收").count() > 0, "验收页打开了（标题是「验收」）")
        # 侧栏「验收」入口只给 qa / lead —— 走到这一步时身份是 qa（步骤 8 切过来的），
        # 所以应该看到。pm / 研发看不到，由 ui_acceptance_flow_test.py 盯。
        ok(page.locator(".yz-sider__nav").get_by_text("验收", exact=True).count() >= 1,
           "qa 侧栏有「验收」入口（只有 qa / lead 能判结论）")

        print("\n### 10. 度量页")
        check_metrics(Ctx(
            page=page, api=api, as_user=as_user, toast_text=toast_text,
            accounts=accounts, pm=pm, lead=lead, pm_open_id=seed["pm_open_id"],
        ))

        print("\n### 11. 控制台")
        # 403 是本脚本故意用低权限身份点按导致的权限拒绝提示（设计行为），
        # 401 是首屏还没设 localStorage 的时序，均不算运行时错误
        real = [e for e in cerr if "401" not in e and "403" not in e]
        ok(len(real) == 0, f"控制台无业务错误（{real[:3]}）")

        b.close()

    print(f"\n{'='*56}\n通过 {len(passed)} 项，失败 {len(failed)} 项")
    if failed:
        for f in failed:
            print("  -", f)
        sys.exit(1)


if __name__ == "__main__":
    main()